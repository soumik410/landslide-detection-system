from risk.rules import evaluate_rules
from risk.model import risk_model

RISK_LEVELS=['LOW','MODERATE','HIGH','SEVERE']

def classify(score):
    return 'SEVERE' if score>=75 else 'HIGH' if score>=50 else 'MODERATE' if score>=25 else 'LOW'

def assess(features):
    rules=evaluate_rules(features); ml=risk_model.score(features)
    # Model score drives demo alarm; rules are independently visible, not blended with probabilities.
    score=rules['rule_score'] if ml is None else ml
    return {'risk_score':score,'risk_level':classify(score),'rule_score':rules['rule_score'],'model_score':ml,'triggered_rules':rules['triggered_rules'],'features':{**features,'model_name':risk_model.name,'rule_hazard':rules['rule_hazard']}}

class AlarmGate:
    def __init__(self): self.up=0; self.down=0; self.active=False
    def gap(self): self.up=self.down=0
    def update(self,score):
        self.up=self.up+1 if score>=50 else 0
        self.down=self.down+1 if score<40 else 0
        raised=not self.active and self.up>=3
        if raised: self.active=True
        elif self.active and self.down>=5: self.active=False
        return raised
