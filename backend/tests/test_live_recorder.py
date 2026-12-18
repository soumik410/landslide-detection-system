import base64, csv, json, tempfile, unittest, uuid
from pathlib import Path
from hardware.live_recorder import record_frame, export_csv

class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.run=str(uuid.uuid4())
    def write(self, mode='hardware', packet=b'{"moisture":7,"dist_cm":null}\r\n', **kw):
        return record_frame(mode, ('2026-12-15T10:00:00+00:00',packet) if packet is not None else None,
            run_id=kw.pop('run_id',self.run), sample_index=1, port='COM3',state=kw.pop('state','calibrating'), directory=kw.pop('directory',self.root), **kw)
    def rows(self): return [json.loads(x) for x in (self.root/(self.run+'.jsonl')).read_text().splitlines()]
    def test_no_demo_or_missing(self):
        for mode in ('simulation','replay'): self.assertIsNone(self.write(mode))
        self.assertIsNone(self.write(packet=None)); self.assertEqual(list(self.root.iterdir()),[])
    def test_exact_bytes_and_calibration(self):
        data=b'{ "moisture":7,"dist_cm":null }\r\n'; self.assertEqual(self.write(packet=data),'saved')
        r=self.rows()[0]; self.assertEqual(base64.b64decode(r['raw_serial_b64']),data);self.assertEqual(r['raw']['moisture'],7);self.assertIsNone(r['assessment']); self.assertEqual(r['state'],'calibrating')
    def test_invalid_frame_preserved(self):
        self.write(packet=b'broken\xff',state='invalid_frame');r=self.rows()[0];self.assertFalse(r['json_object']);self.assertEqual(base64.b64decode(r['raw_serial_b64']),b'broken\xff')
    def test_prediction_not_label(self):
        self.write(assessment={'model_score':95,'risk_score':90}, features={'tilt_deg':8}, alert_id=12, assessment_id=15, alarm_active=True)
        r=self.rows()[0]; self.assertEqual(r['alert_id'],12); self.assertEqual(r['assessment']['model_score'],95);self.assertIsNone(r['observed_label'])
    def test_separate_sessions_and_append(self):
        self.write(); self.write(); self.write(run_id=str(uuid.uuid4()));self.assertEqual(len(self.rows()),2);self.assertEqual(len(list(self.root.glob('*.jsonl'))),2)
    def test_export(self):
        self.write(assessment={'model_score':99}); self.write(); out=self.root/'labels.csv'
        self.assertEqual(export_csv(self.root/(self.run+'.jsonl'),out),2)
        with out.open(newline='') as f: rows=list(csv.DictReader(f))
        self.assertEqual(rows[0]['model_score'],'99');self.assertEqual(rows[0]['observed_label'],'');self.assertEqual(rows[1]['model_score'],'')
        with self.assertRaises(FileExistsError):export_csv(self.root/(self.run+'.jsonl'),out)
    def test_disk_error_nonfatal(self):
        file=self.root/'file';file.write_text('x')
        with self.assertLogs('hardware.live_recorder',level='ERROR'): self.assertEqual(self.write(directory=file),'write_failed')
    def test_nonfinite_input_preserves_bytes(self):
        self.write(packet=b'{"moisture":NaN}'); r=self.rows()[0];self.assertIsNone(r['raw']['moisture']);self.assertEqual(base64.b64decode(r['raw_serial_b64']),b'{"moisture":NaN}')
