"""Run as a separate process: python -m tests.test_api_replay"""
import os,tempfile,time
from pathlib import Path

def main():
    with tempfile.TemporaryDirectory() as d:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(d)/'test.db'),REPLAY_FILE='captures/test/DEMO_test_failure_ramp_01.txt',REPLAY_SPEED='100',SIMULATE_HARDWARE='True',GROQ_API_KEY='')
        from fastapi.testclient import TestClient
        from main import app
        with TestClient(app) as c:
            assert c.get('/').status_code==200
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                status=c.get('/api/status').json()
                if status['state']=='replay_complete': break
                time.sleep(.1)
            assert status['state']=='replay_complete',status
            assert status['model']=='random_forest_DEMO',status
            risk=c.get('/api/risk/current').json(); assert risk['features']['source']=='replay' and risk['features']['run_id']==status['run_id'],risk
            assert risk['risk_level'] in ('HIGH','SEVERE'),risk
            sensor=c.get('/api/sensors/latest').json(); assert sensor['rain_mm_hr_is_proxy']
            alerts=c.get('/api/alerts/').json(); assert len(alerts)==1,alerts
            explanation=c.post('/api/ai/explain').json(); assert explanation['sources'] and explanation['llm_explanation'] is None
            assert 'not a calibrated' in explanation['explanation']
            ack=c.post(f"/api/alerts/{alerts[0]['id']}/acknowledge").json(); assert ack['acknowledged']
            assert not c.get('/api/alerts/').json()
            print('PASS: replay completed; sensor/risk/history, one alert, acknowledgment, grounded offline explanation')
            print('Final risk:',risk['risk_level'],risk['risk_score'],'sources:',[x['source'] for x in explanation['sources']])
            assert c.get('/api/risk/history?limit=5').status_code==200

if __name__=='__main__': main()
