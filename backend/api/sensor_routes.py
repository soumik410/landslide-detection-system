from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from database.repository import get_session, get_latest_reading, get_recent_readings

router = APIRouter(prefix="/api/sensors", tags=["sensors"])


def _serialize_reading(r):
    return {
        "id": r.id,
        "timestamp": r.timestamp.isoformat(),
        "moisture_pct": r.moisture_pct,
        "rain_mm_hr": r.rain_mm_hr,
        "distance_cm": r.distance_cm,
        "displacement_cm": r.displacement_cm,
        "tilt_deg": r.tilt_deg,
        "vibration": r.vibration,
        "rain_wetness_pct": r.rain_mm_hr * 2.5,
        "rain_mm_hr_is_proxy": True,
        "source": (r.raw_frame or {}).get("source", "unknown"),
        "run_id": (r.raw_frame or {}).get("run_id"),
    }


@router.get("/latest")
def latest_reading(request: Request, session: Session = Depends(get_session)):
    from database.models import SensorReading
    import time
    st=request.app.state.monitor_status
    reading=session.query(SensorReading).filter(SensorReading.raw_frame['run_id'].as_string()==st['run_id']).order_by(SensorReading.id.desc()).first()
    if not reading: return {'message':'No readings for current run','current':False}
    t=st['last_sample_monotonic']
    return {**_serialize_reading(reading),'current':st['state'] in ('ready','degraded_distance') and t is not None and time.monotonic()-t<5}


@router.get("/recent")
def recent_readings(limit: int = Query(50, ge=1, le=1000), session: Session = Depends(get_session)):
    readings = get_recent_readings(session, limit=limit)
    return [_serialize_reading(r) for r in readings]