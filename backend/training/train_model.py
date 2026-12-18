"""Group-aware model selection on train only. Synthetic artifact is isolated from hardware."""
import argparse,json,hashlib
from pathlib import Path
import joblib, sklearn, numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import StratifiedGroupKFold, cross_validate
from processing.features import MODEL_FEATURES
from processing.pipeline import SCHEMA_VERSION
from training.evaluate_holdout import load

ROOT=Path(__file__).resolve().parents[1]

def train(folder):
    sessions=load(str(folder))
    if not all(n.startswith('DEMO_') for n in sessions):
        raise ValueError('This trainer is demo-only; real data requires a separately validated training protocol.')
    X=np.vstack([s['X'] for s in sessions.values()]); y=np.concatenate([s['y'] for s in sessions.values()]); groups=np.concatenate([[k]*len(s['y']) for k,s in sessions.items()])
    cv=StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=42)
    candidates={'random_forest':RandomForestClassifier(n_estimators=200,min_samples_leaf=5,class_weight='balanced',random_state=42,n_jobs=2), 'logistic_regression':make_pipeline(StandardScaler(),LogisticRegression(class_weight='balanced',max_iter=1000,random_state=42))}
    scores={}
    for name,model in candidates.items():
        r=cross_validate(model,X,y,groups=groups,cv=cv,scoring=['precision','recall','f1'],error_score='raise')
        scores[name]={k:round(float(np.mean(r['test_'+k])),6) for k in ('precision','recall','f1')}
    winner=max(scores,key=lambda k:scores[k]['f1']); model=candidates[winner].fit(X,y)
    artifact={'model':model,'features':list(MODEL_FEATURES),'schema':SCHEMA_VERSION,'demo':True,'sklearn_version':sklearn.__version__,'name':winner,'train_sessions':sorted(sessions),'cv':scores,'train_rows':len(y),'train_hazard_rows':int(y.sum())}
    path=ROOT/'risk'/'trained_model_DEMO.joblib'; joblib.dump(artifact,path,compress=3)
    report={k:v for k,v in artifact.items() if k!='model'}; report['artifact_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT/'training'/'train_report.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2)); return artifact

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data-dir',default=str(ROOT/'training/data/train')); a=p.parse_args();train(a.data_dir)
