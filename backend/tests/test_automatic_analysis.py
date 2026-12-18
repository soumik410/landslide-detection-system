import tempfile, unittest
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database.models import Base, RiskAssessment, Alert
from agents.automatic_analysis import AlertAnalysis, record_alert, process_one, recover_interrupted, list_jobs

class AutomaticAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.engine=create_engine('sqlite:///'+(Path(self.tmp.name)/'test.db').as_posix())
        Base.metadata.create_all(self.engine)
        self.factory=sessionmaker(bind=self.engine)
    def tearDown(self):
        self.engine.dispose(); self.tmp.cleanup()
    def event(self, source='hardware', score=82):
        with self.factory() as db:
            row=RiskAssessment(risk_score=score,risk_level='SEVERE',model_score=score,rule_score=0,
                triggered_rules=[],features={'source':source,'run_id':'run','quality':'ready','distance_fresh':True,'sample_index':1})
            db.add(row);db.commit(); rid=row.id
            aid=record_alert(db,row,'SEVERE','prototype alert')
        return aid,rid
    def test_hardware_queued(self):
        aid,rid=self.event()
        with self.factory() as db:
            self.assertEqual(db.get(AlertAnalysis,aid).assessment_id,rid)
            self.assertEqual(db.get(AlertAnalysis,aid).state,'queued')
            self.assertIsNotNone(db.get(Alert,aid))
    def test_nonhardware_excluded(self):
        self.event('simulation'); self.event('replay')
        with self.factory() as db:
            self.assertEqual(db.query(Alert).count(),2);self.assertEqual(db.query(AlertAnalysis).count(),0)
    def test_exact_snapshot_and_no_duplicate(self):
        aid,rid=self.event(score=82);self.event(score=95)
        seen=[]
        def analyze(a):
            seen.append(a['risk_score']);return {'explanation':'test'}
        self.assertTrue(process_one(self.factory,analyze)); self.assertTrue(process_one(self.factory,analyze))
        self.assertFalse(process_one(self.factory,analyze));self.assertEqual(seen,[82,95])
        with self.factory() as db:
            j=db.get(AlertAnalysis,aid);self.assertEqual(j.result['assessment_id'],rid)
            self.assertTrue(j.result['historical_snapshot']);self.assertEqual(j.state,'complete')
            self.assertEqual(db.get(RiskAssessment,rid).risk_score,82)
    def test_failure_keeps_alert(self):
        aid,rid=self.event()
        def fail(a):raise RuntimeError('test')
        process_one(self.factory,fail)
        with self.factory() as db:
            self.assertEqual(db.get(AlertAnalysis,aid).state,'failed');self.assertIsNotNone(db.get(Alert,aid))
    def test_persistent_queue(self):
        aid,_=self.event();self.engine.dispose()
        with self.factory() as db:self.assertEqual(list_jobs(db)[0]['state'],'queued')
        self.assertTrue(process_one(self.factory,lambda a:{'explanation':'test'}))
    def test_restart_marks_running_interrupted(self):
        aid,_=self.event()
        with self.factory() as db:db.get(AlertAnalysis,aid).state='running';db.commit()
        recover_interrupted(self.factory)
        with self.factory() as db:self.assertEqual(db.get(AlertAnalysis,aid).state,'interrupted')
        self.assertFalse(process_one(self.factory,lambda a:{}))
    def test_no_data(self):
        self.assertFalse(process_one(self.factory,lambda a:self.fail('unexpected analysis')))
        with self.factory() as db:self.assertEqual(list_jobs(db),[])
