"""Endpoints for the current and historical deterministic risk assessments."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from database.repository import get_session, get_latest_risk, get_recent_risk_assessments

router = APIRouter(prefix="/api/risk", tags=["risk"])


def _serialize_risk(r):
    return {
        "id": r.id,
        "timestamp": r.timestamp.isoformat(),
        "risk_score": r.risk_score,
        "risk_level": r.risk_level,
        "rule_score": r.rule_score,
        "model_score": r.model_score,
        "triggered_rules": r.triggered_rules,
        "has_explanation": bool(r.explanation),
        "features": r.features,
        "prototype_only": True,
    }


@router.get("/current")
def current_risk(request: Request, session: Session = Depends(get_session)):
    from database.models import RiskAssessment
    import time
    st=request.app.state.monitor_status
    risk=session.query(RiskAssessment).filter(RiskAssessment.features['run_id'].as_string()==st['run_id']).order_by(RiskAssessment.id.desc()).first()
    if not risk: return {'message':'No risk assessments for current run','current':False}
    t=st['last_sample_monotonic']
    return {**_serialize_risk(risk),'current':st['state'] in ('ready','degraded_distance') and t is not None and time.monotonic()-t<5}


@router.get("/history")
def risk_history(limit: int = Query(50, ge=1, le=1000), session: Session = Depends(get_session)):
    rows = get_recent_risk_assessments(session, limit=limit)
    return [_serialize_risk(r) for r in rows]