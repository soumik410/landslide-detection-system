from config.settings import settings

def evaluate_rules(f):
    checks={
        'high_soil_wetness': f['moisture_pct'] >= settings.MOISTURE_HIGH_PCT,
        'high_rain_pad_wetness': f['rain_mm_hr'] >= settings.RAIN_HIGH_MM_PER_HR,
        'relative_tilt': f['tilt_deg'] >= settings.TILT_HIGH_DEGREES,
        'relative_displacement': f['displacement_cm'] >= settings.DISPLACEMENT_HIGH_CM,
    }
    triggered=[k for k,v in checks.items() if v]
    # Illustrative combined-condition rule matching demo task; not field thresholds.
    hazard=checks['high_soil_wetness'] and any(checks[k] for k in ('high_rain_pad_wetness','relative_tilt','relative_displacement'))
    return {'triggered_rules':triggered,'rule_score': 60.0 if hazard else (25.0 if triggered else 0.0), 'rule_hazard':hazard}
