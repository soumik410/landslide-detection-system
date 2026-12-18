def run(f):
    return f"Soil wetness proxy {f['moisture_pct']:.1f}%; relative tilt {f['tilt_deg']:.2f} degrees; distance change {f['displacement_cm']:.2f} cm. Data quality: {f.get('quality','unknown')}."
