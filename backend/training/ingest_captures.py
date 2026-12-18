"""
Turn serial-style capture files (.txt, one JSON frame per line, exactly what the Arduino prints) into labelled
session CSVs, using the same code path as `collect_data --from-file`.

  python -m training.ingest_captures --captures-dir captures

Needs captures/manifest.csv with columns: split, session, file, label, hazard_from_seconds
(label = 0 for a whole safe session, or leave it blank and give hazard_from_seconds). Output goes to
training/data/<split>/<session>.csv. Use --interval 0.5 (the sketch sends a frame every 0.5 s).
"""
import argparse
import csv
import os

from training.collect_data import DATA_DIR, _read_file_frames, frames_to_rows, write_csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--captures-dir", default="captures")
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--out-dir", default=DATA_DIR)
    args = ap.parse_args()

    with open(os.path.join(args.captures_dir, "manifest.csv"), newline="") as f:
        manifest = list(csv.DictReader(f))
    for m in manifest:
        if m["label"] != "":
            label = int(m["label"]); label_fn = lambda t, L=label: L
        else:
            hz = float(m["hazard_from_seconds"]); label_fn = lambda t, h=hz: 1 if t >= h else 0
        frames = _read_file_frames(os.path.join(args.captures_dir, m["file"]))
        rows = frames_to_rows(frames, m["session"], label_fn, args.interval)
        write_csv(rows, os.path.join(args.out_dir, m["split"], m["session"] + ".csv"))
        print(f"{m['session']}: {len(rows)} rows, hazard rows {sum(r['label'] for r in rows)}")


if __name__ == "__main__":
    main()
