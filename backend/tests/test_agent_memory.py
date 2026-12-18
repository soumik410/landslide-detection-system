"""Isolated SQLite fixtures, never the user's live database or dashboard."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from database.models import Base, RiskAssessment
from agents.agent_memory import current_memory, prior_runs, note, cloud_context

class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.url = 'sqlite:///' + (Path(self.tmp.name)/'test.db').as_posix()
        self.engine = create_engine(self.url)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.start = datetime(2026, 1, 1)

    def tearDown(self):
        self.db.close(); self.engine.dispose(); self.tmp.cleanup()

    def add(self, i, run='live', source='hardware', quality='ready', dt=None, model=True):
        row = RiskAssessment(timestamp=self.start+timedelta(seconds=i*.5 if dt is None else dt),
            risk_score=float(i), model_score=float(i) if model else None, rule_score=0, risk_level='LOW',
            triggered_rules=[], features=dict(source=source, run_id=run, sample_index=i,
            quality=quality, distance_fresh=quality=='ready', moisture_pct=float(i), rain_wetness_pct=1.,
            tilt_deg=0.1, displacement_cm=.2, vibration=.3))
        self.db.add(row); self.db.commit(); return row

    def fill(self):
        for i in range(1, 13): row=self.add(i)
        return row

    def test_trend_and_snapshot_cutoff(self):
        row=self.fill(); self.add(13)
        m=current_memory(self.db,row)
        self.assertEqual(m['sample_count'],12)
        self.assertEqual(m['trends']['moisture_pct']['delta'],7.)
        self.assertIn('Same-run memory',note(m))

    def test_source_and_run_isolation(self):
        self.add(1,run='old'); self.add(1,run='sim',source='simulation')
        self.add(1,source='replay'); row=self.fill()
        self.assertEqual(current_memory(self.db,row)['sample_count'],12)
        self.assertEqual([r['run_id'] for r in prior_runs(self.db,'live')],['old'])
        self.assertEqual(current_memory(self.db,self.add(13,source='simulation'))['status'],'hardware_only')

    def test_gaps_and_degraded(self):
        self.fill(); row=self.add(14)
        self.assertEqual(current_memory(self.db,row)['sample_count'],1)
        self.assertEqual(current_memory(self.db,self.add(15,quality='degraded_distance'))['status'],'degraded_snapshot')
        row=self.add(16); self.assertEqual(current_memory(self.db,row)['sample_count'],1)
        row=self.add(17,dt=100); self.assertEqual(current_memory(self.db,row)['sample_count'],1)

    def test_no_data(self):
        self.assertEqual(current_memory(self.db,None)['status'],'no_current_hardware_data')
        self.assertEqual(prior_runs(self.db,None),[])

    def test_no_model_and_cloud_privacy(self):
        for i in range(1,13): row=self.add(i,model=False)
        m=current_memory(self.db,row); ctx=cloud_context(m)
        self.assertNotIn('model_score',ctx['trends'])
        for k in ('run_id','assessment_id','start','end'):
            self.assertNotIn(k,ctx)
        self.assertIsNone(cloud_context(current_memory(self.db,None)))

    def test_persists_after_reopening_database(self):
        self.fill(); self.db.close(); self.engine.dispose()
        self.engine=create_engine(self.url); self.db=Session(self.engine)
        rows=prior_runs(self.db,'new_run')
        self.assertEqual(rows[0]['assessment_count'],12)
        self.assertTrue(rows[0]['historical_only'])

    def test_window_bounded(self):
        for i in range(1,250): row=self.add(i)
        m=current_memory(self.db,row)
        self.assertLessEqual(m['sample_count'],240)
        self.assertLessEqual(m['span_seconds'],120)

if __name__=='__main__': unittest.main()
