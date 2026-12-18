"""On-demand analysis; release read transaction before external calls."""
import time
from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.orm import Session
from database.repository import get_session
from database.models import RiskAssessment
from agents.orchestrator import run as run_orchestrator

router = APIRouter(prefix='/api/ai', tags=['ai'])


def hardware_current(status):
    t = status.get('last_sample_monotonic')
    return status.get('state') in ('ready', 'degraded_distance') and t is not None and time.monotonic() - t < 5


@router.post('/explain')
def explain_latest_risk(request: Request, session: Session = Depends(get_session)):
    status = request.app.state.monitor_status
    run_id = status['run_id']
    if status.get('source') == 'hardware' and not hardware_current(status):
        raise HTTPException(409, 'No current hardware assessment. Connect Arduino and complete calibration.')
    latest = session.query(RiskAssessment).filter(RiskAssessment.features['run_id'].as_string() == run_id).order_by(RiskAssessment.id.desc()).first()
    if not latest:
        raise HTTPException(409, 'No risk assessment available yet')
    row_id, timestamp = latest.id, latest.timestamp.isoformat()
    assessment = {'risk_score': latest.risk_score, 'risk_level': latest.risk_level,
                  'triggered_rules': latest.triggered_rules, 'features': latest.features}
    # TERRAWATCH_MEMORY_V1: use only recorded history at or before this snapshot.
    from agents.agent_memory import current_memory, empty
    try:
        assessment['_agent_memory'] = current_memory(session, latest)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Local agent memory unavailable')
        assessment['_agent_memory'] = empty('unavailable')
    session.rollback()  # no SQLite read transaction held while Groq processes the snapshot
    result = run_orchestrator(assessment)
    if status.get('run_id') != run_id or (status.get('source') == 'hardware' and not hardware_current(status)):
        raise HTTPException(409, 'Monitoring session changed or live data became unavailable. Request a new analysis.')
    # Persist only the deterministic explanation, not unvalidated cloud-generated interpretations.
    row = session.get(RiskAssessment, row_id)
    if row is not None:
        row.explanation = result['explanation']; session.commit()
    return {**result, 'risk_level': assessment['risk_level'], 'risk_score': assessment['risk_score'],
            'prototype_only': True, 'source': assessment['features'].get('source', 'unknown'),
            'run_id': run_id, 'assessment_id': row_id, 'assessment_timestamp': timestamp}
# TERRAWATCH_AUTO_ALERT_V1: persisted, historical alert analysis (never current risk).
@router.get('/alert-analyses')
def auto_alert_list(session: Session = Depends(get_session)):
    from agents.automatic_analysis import list_jobs
    from config.settings import settings
    return {'jobs': list_jobs(session), 'cloud_enabled': bool(settings.AUTO_ALERT_GROQ and settings.GROQ_API_KEY.strip()),
            'prototype_only': True}

@router.get('/alert-analyses/{alert_id}')
def auto_alert_detail(alert_id: int, session: Session = Depends(get_session)):
    from agents.automatic_analysis import AlertAnalysis
    row = session.get(AlertAnalysis, alert_id)
    if row is None:
        raise HTTPException(404, 'No automatic hardware analysis for this alert')
    return {'alert_id':row.alert_id, 'assessment_id':row.assessment_id,'state':row.state,
            'detail':row.detail, 'result':row.result, 'prototype_only':True}

# TERRAWATCH_MEMORY_V1: on-demand local observational memory, not a safety assessment.
@router.get('/memory')
def read_agent_memory(request: Request, session: Session = Depends(get_session)):
    from agents.agent_memory import current_memory, prior_runs, empty, LIMIT
    status = request.app.state.monitor_status
    run_id = status.get('run_id')
    memory = empty('no_current_hardware_data')
    if status.get('source') == 'hardware' and run_id and hardware_current(status):
        latest = (session.query(RiskAssessment)
                  .filter(RiskAssessment.features['run_id'].as_string() == run_id,
                          RiskAssessment.features['source'].as_string() == 'hardware')
                  .order_by(RiskAssessment.id.desc()).first())
        memory = current_memory(session, latest)
    historical = prior_runs(session, run_id)
    if status.get('run_id') != run_id or not hardware_current(status):
        memory = empty('no_current_hardware_data')
    return {'current_run': memory, 'previous_hardware_runs': historical,
            'prototype_only': True, 'limitations': LIMIT}
