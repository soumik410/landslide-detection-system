"""TerraWatch live hardware recording installer."""
import os, shutil
from pathlib import Path
from datetime import datetime
MODULE = '"""Hardware-only capture archive. Predictions are not ground-truth labels."""\nimport argparse\nimport base64\nimport csv\nimport json\nimport logging\nimport math\nimport time\nimport uuid\nfrom datetime import datetime, timezone\nfrom pathlib import Path\n\nROOT = Path(__file__).resolve().parents[1] / \'hardware_recordings\'\nLOG = logging.getLogger(__name__)\n_last_error = -float(\'inf\')\nRAW_KEYS = (\'moisture\',\'rain\',\'dist_cm\',\'ax\',\'ay\',\'az\',\'gx\',\'gy\',\'gz\')\nFEATURE_KEYS = (\'moisture_pct\',\'rain_wetness_pct\',\'rain_mm_hr\',\'distance_cm\',\'displacement_cm\',\'tilt_deg\',\'vibration\',\'vibration_std\',\'moisture_roc\',\'rain_roc\',\'displacement_roc\',\'distance_fresh\',\'quality\',\'model_name\')\n\n\ndef clean(value):\n    if isinstance(value,float) and not math.isfinite(value): return None\n    if isinstance(value,dict): return {k:clean(v) for k,v in value.items()}\n    if isinstance(value,(list,tuple)): return [clean(v) for v in value]\n    return value\n\n\ndef record_frame(mode, packet, *, run_id, sample_index, port, state, features=None,\n                 assessment=None, assessment_id=None, alert_id=None, alarm_active=None, directory=None):\n    """Store exact bytes and separately parsed values, including calibration and malformed frames."""\n    if mode != \'hardware\' or packet is None: return None\n    global _last_error\n    try:\n        run_id = str(uuid.UUID(str(run_id)))\n        captured_at, data = packet\n        try:\n            raw = json.loads(data.decode(\'utf-8\'))\n            parsed = isinstance(raw,dict)\n        except (UnicodeError, ValueError):\n            raw, parsed = None, False\n        row = dict(schema_version=1, source=\'hardware\', run_id=run_id,\n                   sample_index=sample_index, timestamp_utc=captured_at, serial_port=port,\n                   raw_serial_b64=base64.b64encode(data).decode(\'ascii\'), raw=clean(raw),\n                   json_object=parsed, state=state, features=clean(features),\n                   assessment=clean(assessment), assessment_id=assessment_id,\n                   alert_id=alert_id, alarm_active=alarm_active, observed_label=None)\n        directory = Path(directory) if directory is not None else ROOT\n        directory.mkdir(parents=True,exist_ok=True)\n        with (directory / (run_id+\'.jsonl\')).open(\'a\', encoding=\'utf-8\', newline=\'\\n\') as file:\n            file.write(json.dumps(row, ensure_ascii=True, allow_nan=False)+\'\\n\')\n        return \'saved\'\n    except Exception:\n        now=time.monotonic()\n        if now-_last_error>=30:\n            LOG.exception(\'Hardware recorder could not save frame; monitoring continues\')\n            _last_error=now\n        return \'write_failed\'\n\n\ndef export_csv(source, destination):\n    fields = [\'timestamp_utc\',\'run_id\',\'sample_index\',\'serial_port\',\'state\',\'json_object\',\n              *[\'raw_\'+k for k in RAW_KEYS], *[\'feature_\'+k for k in FEATURE_KEYS],\n              \'risk_score\',\'model_score\',\'rule_score\',\'risk_level\',\'assessment_id\',\'alert_id\',\'alarm_active\',\'observed_label\',\'observer_notes\']\n    count=0\n    with Path(source).open(encoding=\'utf-8\') as inp, Path(destination).open(\'x\',encoding=\'utf-8\',newline=\'\') as out:\n        writer=csv.DictWriter(out, fieldnames=fields); writer.writeheader()\n        for line in inp:\n            row=json.loads(line)\n            if row.get(\'source\')!=\'hardware\': raise ValueError(\'Not a hardware-only recording\')\n            raw=row.get(\'raw\'); raw=raw if isinstance(raw,dict) else {}\n            f=row.get(\'features\') or {}; a=row.get(\'assessment\') or {}\n            result={k:row.get(k) for k in fields if k in row}\n            result.update({\'raw_\'+k:raw.get(k) for k in RAW_KEYS})\n            result.update({\'feature_\'+k:f.get(k) for k in FEATURE_KEYS})\n            result.update({k:a.get(k) for k in (\'risk_score\',\'model_score\',\'rule_score\',\'risk_level\')})\n            result[\'observed_label\']=\'\'; result[\'observer_notes\']=\'\'\n            writer.writerow(result); count+=1\n    return count\n\n\ndef main():\n    p=argparse.ArgumentParser(description=__doc__)\n    p.add_argument(\'--list\',action=\'store_true\',help=\'List recorded hardware session files\')\n    p.add_argument(\'--export\',nargs=2,metavar=(\'JSONL\',\'CSV\'),help=\'Export a session with blank independent label columns; will not overwrite\')\n    a=p.parse_args()\n    if a.export:\n        print(f\'Exported {export_csv(*a.export)} rows; independently label observations before training.\')\n    else:\n        paths=sorted(ROOT.glob(\'*.jsonl\'))\n        print(\'\\n\'.join(str(x) for x in paths) if paths else \'No recorded hardware sessions yet.\')\n\nif __name__==\'__main__\': main()\n'
TESTS = 'import base64, csv, json, tempfile, unittest, uuid\nfrom pathlib import Path\nfrom hardware.live_recorder import record_frame, export_csv\n\nclass RecorderTests(unittest.TestCase):\n    def setUp(self):\n        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)\n        self.root=Path(self.tmp.name); self.run=str(uuid.uuid4())\n    def write(self, mode=\'hardware\', packet=b\'{"moisture":7,"dist_cm":null}\\r\\n\', **kw):\n        return record_frame(mode, (\'2026-12-15T10:00:00+00:00\',packet) if packet is not None else None,\n            run_id=kw.pop(\'run_id\',self.run), sample_index=1, port=\'COM3\',state=kw.pop(\'state\',\'calibrating\'), directory=kw.pop(\'directory\',self.root), **kw)\n    def rows(self): return [json.loads(x) for x in (self.root/(self.run+\'.jsonl\')).read_text().splitlines()]\n    def test_no_demo_or_missing(self):\n        for mode in (\'simulation\',\'replay\'): self.assertIsNone(self.write(mode))\n        self.assertIsNone(self.write(packet=None)); self.assertEqual(list(self.root.iterdir()),[])\n    def test_exact_bytes_and_calibration(self):\n        data=b\'{ "moisture":7,"dist_cm":null }\\r\\n\'; self.assertEqual(self.write(packet=data),\'saved\')\n        r=self.rows()[0]; self.assertEqual(base64.b64decode(r[\'raw_serial_b64\']),data);self.assertEqual(r[\'raw\'][\'moisture\'],7);self.assertIsNone(r[\'assessment\']); self.assertEqual(r[\'state\'],\'calibrating\')\n    def test_invalid_frame_preserved(self):\n        self.write(packet=b\'broken\\xff\',state=\'invalid_frame\');r=self.rows()[0];self.assertFalse(r[\'json_object\']);self.assertEqual(base64.b64decode(r[\'raw_serial_b64\']),b\'broken\\xff\')\n    def test_prediction_not_label(self):\n        self.write(assessment={\'model_score\':95,\'risk_score\':90}, features={\'tilt_deg\':8}, alert_id=12, assessment_id=15, alarm_active=True)\n        r=self.rows()[0]; self.assertEqual(r[\'alert_id\'],12); self.assertEqual(r[\'assessment\'][\'model_score\'],95);self.assertIsNone(r[\'observed_label\'])\n    def test_separate_sessions_and_append(self):\n        self.write(); self.write(); self.write(run_id=str(uuid.uuid4()));self.assertEqual(len(self.rows()),2);self.assertEqual(len(list(self.root.glob(\'*.jsonl\'))),2)\n    def test_export(self):\n        self.write(assessment={\'model_score\':99}); self.write(); out=self.root/\'labels.csv\'\n        self.assertEqual(export_csv(self.root/(self.run+\'.jsonl\'),out),2)\n        with out.open(newline=\'\') as f: rows=list(csv.DictReader(f))\n        self.assertEqual(rows[0][\'model_score\'],\'99\');self.assertEqual(rows[0][\'observed_label\'],\'\');self.assertEqual(rows[1][\'model_score\'],\'\')\n        with self.assertRaises(FileExistsError):export_csv(self.root/(self.run+\'.jsonl\'),out)\n    def test_disk_error_nonfatal(self):\n        file=self.root/\'file\';file.write_text(\'x\')\n        with self.assertLogs(\'hardware.live_recorder\',level=\'ERROR\'): self.assertEqual(self.write(directory=file),\'write_failed\')\n    def test_nonfinite_input_preserves_bytes(self):\n        self.write(packet=b\'{"moisture":NaN}\'); r=self.rows()[0];self.assertIsNone(r[\'raw\'][\'moisture\']);self.assertEqual(base64.b64decode(r[\'raw_serial_b64\']),b\'{"moisture":NaN}\')\n'

def main():
    root=Path.cwd()
    if not (root/'main.py').is_file() and (root/'backend/main.py').is_file(): root=root/'backend'
    if not (root/'hardware/serial_reader.py').is_file(): raise SystemExit('Run from existing backend folder.')
    staged={}
    def read(rel): return (root/rel).read_text(encoding='utf-8-sig')
    def stage(rel, text):
        p=root/rel; compile(text,str(p),'exec')
        if not p.exists() or read(rel)!=text: staged[p]=text
    def new(rel,text):
        if (root/rel).exists() and read(rel)!=text: raise SystemExit(f'Unexpected existing {rel}; no changes made.')
        stage(rel,text)
    def once(s,a,b):
        if s.count(a)!=1: raise SystemExit('Unexpected backend version at anchor: '+repr(a)+'; no changes made.')
        return s.replace(a,b,1)
    new('hardware/live_recorder.py',MODULE)
    new('tests/test_live_recorder.py',TESTS)
    s=read('hardware/serial_reader.py')
    if 'TERRAWATCH_RAW_RECORD_V1' not in s:
        s=once(s,'import json, random, time, logging','import json, random, time, logging\nfrom datetime import datetime, timezone\n# TERRAWATCH_RAW_RECORD_V1')
        s=once(s,'    def read_raw(self):\n','    def read_raw(self):\n        self.last_packet = None\n')
        s=once(s,"                line=self._ser.readline().decode('utf-8',errors='replace')", "                packet=self._ser.readline()\n                if packet: self.last_packet=(datetime.now(timezone.utc).isoformat(), packet)\n                line=packet.decode('utf-8',errors='replace')")
        stage('hardware/serial_reader.py',s)
    s=read('main.py')
    if 'TERRAWATCH_RAW_RECORD_V1' not in s:
        s=once(s,'from hardware.serial_reader import SerialReader','from hardware.serial_reader import SerialReader\n# TERRAWATCH_RAW_RECORD_V1\nfrom hardware.live_recorder import record_frame')
        s=once(s,'        start=time.monotonic(); raw=None','        start=time.monotonic(); raw=None\n        packet=None; f=None; assessment=None; assessment_id=None; alert_id=None')
        s=once(s,'            raw=await asyncio.to_thread(reader.read_raw)','            raw=await asyncio.to_thread(reader.read_raw)\n            packet=getattr(reader,\'last_packet\',None) if reader.mode==\'hardware\' else None')
        s=once(s,'                    saved_assessment=repository.save_risk_assessment(db,assessment)','                    saved_assessment=repository.save_risk_assessment(db,assessment)\n                    assessment_id=saved_assessment.id')
        s=once(s,"                            record_alert(db,saved_assessment,assessment['risk_level'],message)","                            alert_id=record_alert(db,saved_assessment,assessment['risk_level'],message)")
        s=once(s,"                            repository.create_alert(db,assessment['risk_level'],message)","                            alert_id=repository.create_alert(db,assessment['risk_level'],message).id")
        a="        delay=(.05 if raw is None else 0) if reader.mode=='hardware'"
        b="""        finally:
            if packet is not None:
                result=record_frame(reader.mode,packet,run_id=status['run_id'],sample_index=reader.index,
                    port=reader.port,state=status['state'],features=f,assessment=assessment,
                    assessment_id=assessment_id,alert_id=alert_id,alarm_active=status['alarm_active'])
                status['last_recording_write']=result
        delay=(.05 if raw is None else 0) if reader.mode=='hardware'"""
        s=once(s,a,b)
        stage('main.py',s)
    # Keep recording data local and avoid committing it by accident.
    p=root.parent/'.gitignore'
    original=p.read_text(encoding='utf-8-sig') if p.exists() else ''
    if '/backend/hardware_recordings/' not in original.splitlines(): staged[p]=original.rstrip()+'\n/backend/hardware_recordings/\n'
    backup=root/('raw_recorder_backup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for p in staged:
        if p.exists():
            dest=backup/p.relative_to(root.parent);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
    changed=[]
    try:
        for p,text in staged.items():
            p.parent.mkdir(parents=True,exist_ok=True); tmp=p.with_name(p.name+'.raw.tmp');tmp.write_text(text,encoding='utf-8');os.replace(tmp,p);changed.append(p);print('Updated:',p.relative_to(root.parent))
    except Exception:
        for p in reversed(changed):
            src=backup/p.relative_to(root.parent)
            if src.exists(): shutil.copy2(src,p)
            else: p.unlink(missing_ok=True)
        raise
    print('Hardware recorder installed. No simulation, replay, model, alert logic, dashboard or .env changes.')
    print('Recordings will appear only when live serial frames arrive. Keep files private and monitor disk usage.')
    if staged: print('Backup:',backup)

if __name__=='__main__': main()
