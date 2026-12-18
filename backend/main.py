import asyncio,logging,contextlib,time,uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI
from config.settings import settings
from database.models import init_db,SessionLocal
from database import repository
# TERRAWATCH_AUTO_ALERT_V1
from agents.automatic_analysis import record_alert, start_worker
from hardware.serial_reader import SerialReader
# TERRAWATCH_RAW_RECORD_V1
from hardware.live_recorder import record_frame
# TERRAWATCH_SENSOR_HEALTH_V1
from hardware.sensor_health import sensor_health
from processing.pipeline import SensorPipeline
from risk.fusion import assess, AlarmGate
from risk.model import risk_model
from api import sensor_routes,risk_routes,alert_routes,ai_routes

logging.basicConfig(level=logging.INFO)
logger=logging.getLogger(__name__)
status={'source':settings.source,'state':'not_started','model':risk_model.name,'run_id':None,'last_sample_monotonic':None,'alarm_active':False}

async def monitoring_loop(reader):
    pipeline=SensorPipeline(settings.POLL_INTERVAL_SECONDS); gate=AlarmGate()
    generation=0; last_valid_frame=None; session_lost=False
    while True:
        start=time.monotonic(); raw=None
        packet=None; f=None; assessment=None; assessment_id=None; alert_id=None
        try:
            raw=await asyncio.to_thread(reader.read_raw)
            packet=getattr(reader,'last_packet',None) if reader.mode=='hardware' else None
            if reader.eof:
                status['state']='replay_complete'; break
            if reader.mode=='hardware':
                status.update(serial_port=reader.port,serial_detail=reader.detail)
                if reader.generation!=generation:
                    generation=reader.generation; pipeline=SensorPipeline(settings.POLL_INTERVAL_SECONDS); gate=AlarmGate()
                    status.update(run_id=str(uuid.uuid4()),last_sample_monotonic=None,alarm_active=None)
                    last_valid_frame=None; session_lost=False
                if reader.connection_state!='receiving':
                    status.update(state=reader.connection_state,alarm_active=None)
                    if reader.connection_state=='waiting_for_hardware' or last_valid_frame is not None:
                        session_lost=True
                    gate.gap()
                    await asyncio.sleep(.25); continue
                if raw is None:
                    gate.gap()
                    status.update(state='invalid_frame',alarm_active=None)
                    if last_valid_frame is not None and time.monotonic()-last_valid_frame>=5: session_lost=True
                    await asyncio.sleep(.05); continue
                if session_lost:
                    pipeline=SensorPipeline(settings.POLL_INTERVAL_SECONDS); gate=AlarmGate()
                    status.update(run_id=str(uuid.uuid4()),last_sample_monotonic=None,alarm_active=None)
                    reader.index=1; last_valid_frame=None; session_lost=False
            f=pipeline.process(raw)
            status['state']=pipeline.status
            if f is None:
                gate.gap()
                if reader.mode=='hardware':
                    status['alarm_active']=None
                    if pipeline.status=='invalid_frame' and last_valid_frame is not None and time.monotonic()-last_valid_frame>=5: session_lost=True
            else:
                f.update({'source':reader.mode,'run_id':status['run_id'],'sample_index':reader.index,'sample_time_s':(reader.index-1)*settings.POLL_INTERVAL_SECONDS})
                assessment=assess(f); raised=gate.update(assessment['risk_score']); status['alarm_active']=gate.active
                assessment['features']['alarm_active']=gate.active
                with SessionLocal() as db:
                    repository.save_sensor_reading(db,f,{**raw,'distance_cm':f['distance_cm'],'source':reader.mode,'run_id':status['run_id']})
                    saved_assessment=repository.save_risk_assessment(db,assessment)
                    assessment_id=saved_assessment.id
                    if raised:
                        message=f"[{reader.mode.upper()} / PROTOTYPE] Sustained elevated indicator ({assessment['risk_score']}/100). Not a validated public warning."
                        try:
                            alert_id=record_alert(db,saved_assessment,assessment['risk_level'],message)
                        except Exception:
                            db.rollback()
                            logger.exception('Automatic analysis enqueue unavailable; saving original alert')
                            alert_id=repository.create_alert(db,assessment['risk_level'],message).id
                status['last_sample_monotonic']=time.monotonic(); last_valid_frame=status['last_sample_monotonic']
        except Exception:
            logger.exception('Monitoring failed'); status.update(state='error',alarm_active=None); gate.gap()
        finally:
            try:
                sensor_health.observe(mode=reader.mode,run_id=status['run_id'],packet=packet,raw=raw,state=status['state'])
            except Exception:
                logger.exception('Sensor diagnostics failed; monitoring continues')
            if packet is not None:
                result=record_frame(reader.mode,packet,run_id=status['run_id'],sample_index=reader.index,
                    port=reader.port,state=status['state'],features=f,assessment=assessment,
                    assessment_id=assessment_id,alert_id=alert_id,alarm_active=status['alarm_active'])
                status['last_recording_write']=result
        delay=(.05 if raw is None else 0) if reader.mode=='hardware' else max(0,settings.POLL_INTERVAL_SECONDS/(settings.REPLAY_SPEED if reader.mode=='replay' else 1)-(time.monotonic()-start))
        await asyncio.sleep(delay)

@asynccontextmanager
async def lifespan(app):
    if settings.POLL_INTERVAL_SECONDS!=.5 or not 0<settings.REPLAY_SPEED<=100: raise ValueError('Model expects 0.5 s samples; replay speed must be 0–100')
    init_db(); status.update(state='waiting_for_hardware' if settings.source=='hardware' else 'calibrating',run_id=str(uuid.uuid4()),last_sample_monotonic=None,alarm_active=None if settings.source=='hardware' else False)
    reader=SerialReader()
    analysis_worker=None
    try:
        analysis_worker=start_worker()
    except Exception:
        logger.exception('Automatic analysis worker unavailable; monitoring continues')
    task=asyncio.create_task(monitoring_loop(reader))
    try: yield
    finally:
        if analysis_worker: analysis_worker[0].set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError): await task
        try:
            reader.close(); status['state']='stopped'
        finally:
            if analysis_worker:
                await asyncio.to_thread(analysis_worker[1].join, 30)
                if analysis_worker[1].is_alive(): logger.warning('Alert analysis still finishing; incomplete jobs marked interrupted on next start')

app=FastAPI(title=settings.APP_NAME,lifespan=lifespan)
app.state.monitor_status=status
for module in (sensor_routes,risk_routes,alert_routes,ai_routes): app.include_router(module.router)

@app.get('/')
def root(): return {'status':'ok','app':settings.APP_NAME,'prototype_only':True,'docs':'/docs'}

@app.get('/api/status')
def current_status():
    t=status['last_sample_monotonic']; age=time.monotonic()-t if t is not None else None
    return {**{k:v for k,v in status.items() if k!='last_sample_monotonic'},'sample_age_s':age,'current':status['state'] in ('ready','degraded_distance') and age is not None and age<5,'prototype_only':True}

# ================= FRONTEND DASHBOARD =================

from pathlib import Path
from fastapi.staticfiles import StaticFiles

FRONTEND_DIR = (
    Path(__file__).resolve().parent.parent
    / "frontend"
    / "terrawatch-dashboard-addon"
    / "dashboard"
)

app.mount(
    "/dashboard",
    StaticFiles(directory=FRONTEND_DIR, html=True),
    name="dashboard"
)

@app.get('/api/sensors/health')
def hardware_health():
    return sensor_health.snapshot(mode=status['source'],run_id=status['run_id'],state=status['state'],port=status.get('serial_port'),detail=status.get('serial_detail'))
