"""Convert raw NDJSON into labelled CSV; no fitting or future frames used."""
import argparse
import csv
import json
from pathlib import Path
from processing.pipeline import SensorPipeline
from processing.features import MODEL_FEATURES

DATA_DIR = str(Path(__file__).resolve().parent / 'data')


def _read_file_frames(path):
    with open(path, encoding='utf-8-sig') as f:
        for line in f:
            try:
                yield json.loads(line)
            except (ValueError, TypeError):
                yield None  # preserve sample index/time for malformed lines


def frames_to_rows(frames, session, label_fn, interval):
    pipeline = SensorPipeline(interval)
    rows = []
    for i, raw in enumerate(frames):
        t = i * interval
        features = pipeline.process(raw)
        if features is not None:
            rows.append({'session':session,'t':t,'label':label_fn(t), **{k:features[k] for k in MODEL_FEATURES}})
    return rows


def write_csv(rows, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['session','t','label',*MODEL_FEATURES]); w.writeheader(); w.writerows(rows)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--session',required=True); ap.add_argument('--from-file',required=True)
    ap.add_argument('--interval',type=float,default=.5); ap.add_argument('--out-dir',default=DATA_DIR)
    g=ap.add_mutually_exclusive_group(required=True); g.add_argument('--label',type=int,choices=[0,1]); g.add_argument('--hazard-from',type=float)
    a=ap.parse_args()
    if Path(a.session).name != a.session: ap.error('Use a simple session name')
    if a.label == 1 or (a.hazard_from is not None and a.hazard_from < 10): ap.error('Start each capture with at least 10 s of known stable baseline')
    label=lambda t: a.label if a.label is not None else int(t>=a.hazard_from)
    rows=frames_to_rows(_read_file_frames(a.from_file),a.session,label,a.interval)
    if not rows: ap.error('No usable frames after calibration')
    write_csv(rows,Path(a.out_dir)/(a.session+'.csv')); print(f'{len(rows)} usable rows')

if __name__=='__main__': main()
