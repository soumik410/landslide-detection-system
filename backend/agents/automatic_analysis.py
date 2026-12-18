"""Durable, read-only analysis of a recorded hardware alert, off the monitoring loop."""
import logging
import threading
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, JSON, DateTime
from database.models import Base, SessionLocal, RiskAssessment, Alert
from config.settings import settings

log = logging.getLogger(__name__)
LIMIT = 'Historical alert snapshot; experimental model, not a validated public warning. AI review is not independent scientific verification.'

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class AlertAnalysis(Base):
    __tablename__ = 'alert_analyses'
    alert_id = Column(Integer, primary_key=True)
    assessment_id = Column(Integer, nullable=False)
    state = Column(String(20), nullable=False, default='queued')
    created_at = Column(DateTime, nullable=False, default=now)
    finished_at = Column(DateTime, nullable=True)
    result = Column(JSON, nullable=True)
    detail = Column(Text, nullable=True)


def record_alert(db, assessment_row, risk_level, message):
    """Store alert and analysis job atomically; never enqueue replay/simulation."""
    alert = Alert(risk_level=risk_level, message=message)
    db.add(alert)
    db.flush()
    f = assessment_row.features or {}
    if f.get('source') == 'hardware' and f.get('run_id'):
        db.add(AlertAnalysis(alert_id=alert.id, assessment_id=assessment_row.id, state='queued'))
    db.commit()
    return alert.id


def recover_interrupted(session_factory=SessionLocal):
    # Single server worker only; do not silently repeat prior external requests.
    with session_factory() as db:
        db.query(AlertAnalysis).filter_by(state='running').update(
            {'state':'interrupted', 'detail':'Server stopped before analysis completed.', 'finished_at':now()})
        db.commit()


def analyze_snapshot(assessment):
    from agents.orchestrator import run
    result = run(assessment, llm_enabled=bool(settings.AUTO_ALERT_GROQ and settings.GROQ_API_KEY.strip()))
    try:
        from risk.model_attribution import explain_model, agent_note
    except ImportError:
        pass  # SHAP upgrade optional
    else:
        try:
            attribution = explain_model(assessment['features'], assessment['model_score'])
            result['model_attribution'] = attribution
            result['sub_agent_notes']['model_attribution_agent'] = agent_note(attribution)
        except Exception:
            log.exception('Optional alert attribution unavailable')
    return result


def process_one(session_factory=SessionLocal, analyze=analyze_snapshot):
    """Claim one queued event, close DB before reasoning, store a historical snapshot."""
    with session_factory() as db:
        job = db.query(AlertAnalysis).filter_by(state='queued').order_by(AlertAnalysis.alert_id).first()
        if job is None:
            return False
        aid, rid = job.alert_id, job.assessment_id
        claimed = db.query(AlertAnalysis).filter_by(alert_id=aid, state='queued').update({'state':'running'})
        db.commit()
        if not claimed:
            return True
    try:
        with session_factory() as db:
            row = db.get(RiskAssessment, rid)
            if row is None or (row.features or {}).get('source') != 'hardware':
                raise ValueError('Hardware snapshot missing')
            f = dict(row.features)
            assessment = {'risk_score':row.risk_score, 'risk_level':row.risk_level,
                          'model_score':row.model_score, 'rule_score':row.rule_score,
                          'triggered_rules':row.triggered_rules or [], 'features':f}
            meta = {'assessment_id':rid, 'assessment_timestamp':row.timestamp.isoformat(),
                    'source':'hardware', 'run_id':f.get('run_id'), 'quality':f.get('quality'),
                    'risk_score':row.risk_score, 'risk_level':row.risk_level, 'model_score':row.model_score}
            try:
                from agents.agent_memory import current_memory, empty
                assessment['_agent_memory'] = current_memory(db,row)
            except Exception:
                log.warning('Alert memory unavailable', exc_info=True)
        result = analyze(assessment)
        payload = {**result, **meta, 'historical_snapshot':True, 'prototype_only':True,
                   'limitations':LIMIT, 'cloud_enabled':bool(settings.AUTO_ALERT_GROQ and settings.GROQ_API_KEY.strip())}
        state, detail = 'complete', None
    except Exception as exc:
        log.warning('Alert analysis failed: %s', type(exc).__name__)
        payload, state, detail = None, 'failed', 'Analysis unavailable; stored alert and monitoring are unchanged.'
    with session_factory() as db:
        db.query(AlertAnalysis).filter_by(alert_id=aid,state='running').update(
            {'state':state,'detail':detail,'result':payload,'finished_at':now()})
        db.commit()
    return True


def worker(stop):
    while not stop.is_set():
        try:
            if process_one():
                # At most one analysis at a time, with a small pause between jobs.
                stop.wait(1)
                continue
        except Exception:
            log.exception('Automatic analysis worker error')
        stop.wait(1)


def start_worker():
    recover_interrupted()
    stop = threading.Event()
    thread = threading.Thread(target=worker,args=(stop,),name='alert-analysis',daemon=True)
    thread.start()
    return stop,thread


def list_jobs(db, limit=20):
    rows = db.query(AlertAnalysis).order_by(AlertAnalysis.alert_id.desc()).limit(limit).all()
    return [{'alert_id':r.alert_id,'assessment_id':r.assessment_id,'state':r.state,
             'created_at':r.created_at.isoformat(),'finished_at':r.finished_at.isoformat() if r.finished_at else None,
             'detail':r.detail} for r in rows]
