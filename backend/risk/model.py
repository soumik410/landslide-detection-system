"""Experimental classifier: live inference allowed; field accuracy unknown."""
import logging
from pathlib import Path
from config.settings import settings
from processing.features import MODEL_FEATURES
from processing.pipeline import SCHEMA_VERSION

class RiskModel:
    def __init__(self):
        self.model=None
        self.name='illustrative_rules_only'
        if not settings.ENABLE_DEMO_MODEL:
            return
        try:
            import joblib, sklearn
            path=Path(__file__).with_name('trained_model_DEMO.joblib')
            a=joblib.load(path) # only load the locally generated trusted artifact
            if a['schema']!=SCHEMA_VERSION or a['features']!=list(MODEL_FEATURES) or not a['demo'] or a['sklearn_version']!=sklearn.__version__:
                raise ValueError('Artifact/schema/version mismatch; retrain')
            self.model=a['model']; self.name=a['name']+'_DEMO'
        except Exception as exc:
            if settings.source == 'hardware':
                raise RuntimeError('Live Arduino ML could not load the existing classifier; check the artifact and installed scikit-learn version.') from exc
            logging.warning('Demo model unavailable: %s',exc)

    def score(self,features):
        if self.model is None: return None
        return round(float(self.model.predict_proba([[features[k] for k in MODEL_FEATURES]])[0][list(self.model.classes_).index(1)])*100,4)

risk_model=RiskModel()
