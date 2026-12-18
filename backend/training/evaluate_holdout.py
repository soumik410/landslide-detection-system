"""
Train on one folder of session CSVs, evaluate on a SEPARATE folder (a true hold-out), using the same model
settings as train_model.py.

  python -m training.evaluate_holdout --train-dir training/data/train --test-dir training/data/test

Reports hazard precision/recall/F1/ROC-AUC, and the numbers that matter for early warning:
  * lead time: seconds between the true hazard start (label flips to 1) and the first alarm (positive for
    3 consecutive frames). Negative = the alarm came late.
  * false alarms: safe sessions that triggered an alarm.
"""
import argparse
import csv
import glob
import os
import sys
from collections import defaultdict

import numpy as np

from processing.features import MODEL_FEATURES

DEBOUNCE = 3


def load(folder):
    sessions = defaultdict(lambda: {"X": [], "y": [], "t": []})
    for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                s = sessions[row["session"]]
                s["X"].append([float(row[n]) for n in MODEL_FEATURES])
                s["y"].append(int(row["label"]))
                s["t"].append(float(row["t"]))
    if not sessions:
        sys.exit(f"No CSV files in {folder}")
    return {k: {kk: np.array(vv) for kk, vv in v.items()} for k, v in sessions.items()}


def first_alarm(prob, t, thr=0.5):
    run = 0
    for p, ti in zip(prob, t):
        run = run + 1 if p >= thr else 0
        if run >= DEBOUNCE:
            return ti
    return None


def main():
    import json, joblib
    from pathlib import Path
    from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, roc_auc_score, accuracy_score
    from processing.pipeline import SCHEMA_VERSION
    ap=argparse.ArgumentParser(); ap.add_argument('--train-dir',required=True); ap.add_argument('--test-dir',required=True)
    args=ap.parse_args(); tr,te=load(args.train_dir),load(args.test_dir)
    root=Path(__file__).resolve().parents[1]
    artifact=joblib.load(root/'risk/trained_model_DEMO.joblib')
    assert artifact['schema']==SCHEMA_VERSION and artifact['features']==list(MODEL_FEATURES)
    assert set(tr)==set(artifact['train_sessions']) and not set(tr)&set(te)
    model=artifact['model']; col=list(model.classes_).index(1)
    yt,yp,pr=[],[],[]; details=[]; leads=[]
    for name,s in sorted(te.items()):
        prob=model.predict_proba(s['X'])[:,col]; pred=(prob>=.5).astype(int)
        yt.extend(s['y']);yp.extend(pred);pr.extend(prob)
        # Reset debounce on gaps; report first alarm and post-onset detection separately.
        run=0; alarms=[]; prev=None
        for p,t in zip(prob,s['t']):
            if prev is not None and t-prev>.51: run=0
            run=run+1 if p>=.5 else 0
            if run>=DEBOUNCE: alarms.append(float(t))
            prev=t
        hz=float(s['t'][np.argmax(s['y']==1)]) if s['y'].max()==1 else None
        alarm=alarms[0] if alarms else None
        lead=hz-alarm if hz is not None and alarm is not None else None
        if lead is not None: leads.append(lead)
        details.append({'session':name,'hazard_from_s':hz,'first_alarm_s':alarm,'lead_s':lead,'alarm_at_or_after_onset':bool(hz is not None and any(t>=hz for t in alarms))})
    p,r,f,_=precision_recall_fscore_support(yt,yp,average='binary',zero_division=0)
    tn,fp,fn,tp=map(int,confusion_matrix(yt,yp,labels=[0,1]).ravel())
    report={'model':artifact['name'],'synthetic_only':True,'train_sessions':len(tr),'test_sessions':len(te),'test_rows':len(yt),'accuracy':float(accuracy_score(yt,yp)),'precision':float(p),'recall':float(r),'f1':float(f),'roc_auc':float(roc_auc_score(yt,pr)),'confusion_matrix':{'tn':tn,'fp':fp,'fn':fn,'tp':tp},'safe_sessions_with_alarm':sum(d['hazard_from_s'] is None and d['first_alarm_s'] is not None for d in details),'hazard_sessions_missed':sum(d['hazard_from_s'] is not None and not d['alarm_at_or_after_onset'] for d in details),'mean_first_alarm_lead_s':float(np.mean(leads)) if leads else None,'min_lead_s':min(leads) if leads else None,'max_lead_s':max(leads) if leads else None,'sessions':details}
    (root/'training/holdout_report.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))

if __name__=='__main__': main()
