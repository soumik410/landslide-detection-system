import unittest
from processing.pipeline import SensorPipeline
from processing.features import MODEL_FEATURES
from risk.fusion import AlarmGate
from training.collect_data import frames_to_rows
from rag.retriever import retrieve

RAW={'moisture':5,'rain':12,'dist_cm':60,'ax':-9.6,'ay':.55,'az':-1,'gx':-1.7,'gy':1.55,'gz':1.4}

class PipelineTests(unittest.TestCase):
    def calibrated(self):
        p=SensorPipeline()
        for _ in range(20): self.assertIsNone(p.process(RAW))
        return p
    def test_sideways_baseline_and_bias(self):
        p=self.calibrated(); f=p.process(RAW)
        self.assertAlmostEqual(f['tilt_deg'],0,places=3); self.assertEqual(f['vibration'],0)
        self.assertEqual(f['displacement_cm'],0); self.assertLess(f['rain_mm_hr'],1)
        self.assertTrue(all(k in f for k in MODEL_FEATURES))
    def test_far_echo_and_null(self):
        p=self.calibrated(); p.process(RAW)
        f=p.process({**RAW,'dist_cm':257.9}); self.assertFalse(f['distance_fresh']); self.assertEqual(f['distance_cm'],60)
        p.process({**RAW,'dist_cm':None}); p.process({**RAW,'dist_cm':None})
        self.assertIsNone(p.process({**RAW,'dist_cm':None})); self.assertEqual(p.status,'invalid_frame')
        self.assertEqual(p.process(RAW)['quality'],'ready')
    def test_no_fabricated_imu(self):
        p=self.calibrated(); self.assertIsNone(p.process({**RAW,'gx':None})); self.assertIsNone(p.process({**RAW,'moisture':float('nan')}))
    def test_no_future_frames_or_labels_in_features(self):
        rows=frames_to_rows([RAW]*25,'DEMO_test',lambda t:int(t>=11),.5)
        self.assertEqual(len(rows),5); self.assertEqual(rows[0]['t'],10); self.assertEqual(rows[-1]['label'],1)
        p=self.calibrated(); f=p.process(RAW)
        self.assertEqual([rows[0][k] for k in MODEL_FEATURES],[f[k] for k in MODEL_FEATURES])
    def test_alarm_gate(self):
        g=AlarmGate(); self.assertFalse(g.update(60)); g.gap(); self.assertFalse(g.update(60)); self.assertFalse(g.update(60)); self.assertTrue(g.update(60)); self.assertFalse(g.update(90))
        for _ in range(5): g.update(20)
        self.assertFalse(g.active)
    def test_rag_category(self):
        hits=retrieve('synthetic hazard saturated soil',category='historical')
        self.assertTrue(hits); self.assertTrue(all(h['category']=='historical' for h in hits))

if __name__=='__main__': unittest.main()
