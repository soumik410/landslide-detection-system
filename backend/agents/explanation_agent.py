def run(a,notes):
    f=a['features']
    return (f"Prototype indicator: {a['risk_level']} ({a['risk_score']:.2f}/100), source {f.get('source','unknown')}, "
            f"model {f.get('model_name','unknown')}. " + ' '.join(notes[k] for k in ('sensor_agent','rain_agent','movement_agent')) +
            f" Rules met: {', '.join(a['triggered_rules']) or 'none'}. Sustained alarm: {f.get('alarm_active',False)}. "
            'The score is not a calibrated landslide probability or public safety instruction.')
