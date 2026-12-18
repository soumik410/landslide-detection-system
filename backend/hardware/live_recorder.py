"""Hardware-only capture archive. Predictions are not ground-truth labels."""
import argparse
import base64
import csv
import json
import logging
import math
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'hardware_recordings'
LOG = logging.getLogger(__name__)
_last_error = -float('inf')
RAW_KEYS = ('moisture','rain','dist_cm','ax','ay','az','gx','gy','gz')
FEATURE_KEYS = ('moisture_pct','rain_wetness_pct','rain_mm_hr','distance_cm','displacement_cm','tilt_deg','vibration','vibration_std','moisture_roc','rain_roc','displacement_roc','distance_fresh','quality','model_name')


def clean(value):
    if isinstance(value,float) and not math.isfinite(value): return None
    if isinstance(value,dict): return {k:clean(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [clean(v) for v in value]
    return value


def record_frame(mode, packet, *, run_id, sample_index, port, state, features=None,
                 assessment=None, assessment_id=None, alert_id=None, alarm_active=None, directory=None):
    """Store exact bytes and separately parsed values, including calibration and malformed frames."""
    if mode != 'hardware' or packet is None: return None
    global _last_error
    try:
        run_id = str(uuid.UUID(str(run_id)))
        captured_at, data = packet
        try:
            raw = json.loads(data.decode('utf-8'))
            parsed = isinstance(raw,dict)
        except (UnicodeError, ValueError):
            raw, parsed = None, False
        row = dict(schema_version=1, source='hardware', run_id=run_id,
                   sample_index=sample_index, timestamp_utc=captured_at, serial_port=port,
                   raw_serial_b64=base64.b64encode(data).decode('ascii'), raw=clean(raw),
                   json_object=parsed, state=state, features=clean(features),
                   assessment=clean(assessment), assessment_id=assessment_id,
                   alert_id=alert_id, alarm_active=alarm_active, observed_label=None)
        directory = Path(directory) if directory is not None else ROOT
        directory.mkdir(parents=True,exist_ok=True)
        with (directory / (run_id+'.jsonl')).open('a', encoding='utf-8', newline='\n') as file:
            file.write(json.dumps(row, ensure_ascii=True, allow_nan=False)+'\n')
        return 'saved'
    except Exception:
        now=time.monotonic()
        if now-_last_error>=30:
            LOG.exception('Hardware recorder could not save frame; monitoring continues')
            _last_error=now
        return 'write_failed'


def export_csv(source, destination):
    fields = ['timestamp_utc','run_id','sample_index','serial_port','state','json_object',
              *['raw_'+k for k in RAW_KEYS], *['feature_'+k for k in FEATURE_KEYS],
              'risk_score','model_score','rule_score','risk_level','assessment_id','alert_id','alarm_active','observed_label','observer_notes']
    count=0
    with Path(source).open(encoding='utf-8') as inp, Path(destination).open('x',encoding='utf-8',newline='') as out:
        writer=csv.DictWriter(out, fieldnames=fields); writer.writeheader()
        for line in inp:
            row=json.loads(line)
            if row.get('source')!='hardware': raise ValueError('Not a hardware-only recording')
            raw=row.get('raw'); raw=raw if isinstance(raw,dict) else {}
            f=row.get('features') or {}; a=row.get('assessment') or {}
            result={k:row.get(k) for k in fields if k in row}
            result.update({'raw_'+k:raw.get(k) for k in RAW_KEYS})
            result.update({'feature_'+k:f.get(k) for k in FEATURE_KEYS})
            result.update({k:a.get(k) for k in ('risk_score','model_score','rule_score','risk_level')})
            result['observed_label']=''; result['observer_notes']=''
            writer.writerow(result); count+=1
    return count


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--list',action='store_true',help='List recorded hardware session files')
    p.add_argument('--export',nargs=2,metavar=('JSONL','CSV'),help='Export a session with blank independent label columns; will not overwrite')
    a=p.parse_args()
    if a.export:
        print(f'Exported {export_csv(*a.export)} rows; independently label observations before training.')
    else:
        paths=sorted(ROOT.glob('*.jsonl'))
        print('\n'.join(str(x) for x in paths) if paths else 'No recorded hardware sessions yet.')

if __name__=='__main__': main()
