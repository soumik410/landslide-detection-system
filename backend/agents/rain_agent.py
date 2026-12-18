def run(f):
    return f"Rain-pad wetness proxy {f['rain_mm_hr']*2.5:.1f}%; trend {f['rain_roc']*2.5:+.2f} percentage points/s. This is not measured rainfall intensity."
