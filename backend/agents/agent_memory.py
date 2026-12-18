"""Persistent observational memory backed by existing hardware-only risk records.

Read-only: no writes, new samples, training, risk decisions or alarm control.
"""
import math
from datetime import timedelta
from statistics import median
from sqlalchemy import func
from database.models import RiskAssessment

WINDOW_SECONDS = 120
MAX_ROWS = 240
EDGE = 5
LIMIT = ('Recorded prototype observations, not verified slope events. '
         'Trends are descriptive, not forecasts or safety decisions. Relative measurements '
         'from separately calibrated runs are not directly comparable.')
FIELDS = {'moisture_pct': 'soil wetness proxy (percentage points)',
          'rain_wetness_pct': 'rain-pad wetness proxy (percentage points)',
          'tilt_deg': 'relative tilt (degrees)',
          'displacement_cm': 'relative displacement (cm)',
          'vibration': 'gyro residual (degrees/s)',
          'risk_score': 'prototype indicator (points)',
          'model_score': 'experimental ML score (points)'}


def finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def empty(reason):
    return {'status': reason, 'sample_count': 0, 'trends': {}, 'limitations': LIMIT}


def current_memory(session, latest):
    """As-of snapshot, bounded to the contiguous ready tail of this calibration run."""
    if latest is None:
        return empty('no_current_hardware_data')
    f = latest.features or {}
    run_id = f.get('run_id')
    if f.get('source') != 'hardware' or not run_id:
        return empty('hardware_only')
    if f.get('quality') != 'ready' or f.get('distance_fresh') is not True:
        return empty('degraded_snapshot')
    R = RiskAssessment
    rows = (session.query(R).filter(R.features['source'].as_string() == 'hardware',
                R.features['run_id'].as_string() == run_id, R.id <= latest.id,
                R.timestamp >= latest.timestamp - timedelta(seconds=WINDOW_SECONDS),
                R.timestamp <= latest.timestamp).order_by(R.id.desc()).limit(MAX_ROWS).all())
    tail = []
    for row in rows:
        x = row.features or {}
        idx = x.get('sample_index')
        if (x.get('quality') != 'ready' or x.get('distance_fresh') is not True
                or not isinstance(idx, int) or isinstance(idx, bool)):
            break
        if tail:
            previous = tail[-1]
            dt = (previous.timestamp - row.timestamp).total_seconds()
            if (previous.features['sample_index'] - idx != 1 or not 0 <= dt <= 3):
                break
        tail.append(row)
    tail.reverse()
    result = empty('insufficient_history')
    result.update(sample_count=len(tail), run_id=run_id, assessment_id=latest.id)
    if tail:
        result.update(start=tail[0].timestamp.isoformat(), end=tail[-1].timestamp.isoformat(),
                      span_seconds=round((tail[-1].timestamp-tail[0].timestamp).total_seconds(), 3))
    if len(tail) < EDGE*2:
        return result
    def value(row, key):
        return getattr(row, key) if key in ('risk_score', 'model_score') else row.features.get(key)
    for key, unit in FIELDS.items():
        vals = [value(row, key) for row in tail]
        if not all(finite(v) for v in vals):
            continue
        first, last = median(vals[:EDGE]), median(vals[-EDGE:])
        result['trends'][key] = {'label': unit, 'initial_median': round(first, 4),
                                 'recent_median': round(last, 4), 'delta': round(last-first, 4)}
    result['status'] = 'ready' if result['trends'] else 'insufficient_history'
    return result


def prior_runs(session, current_run):
    """Last three hardware run summaries; strictly historical, not agent evidence of a real event."""
    R = RiskAssessment
    run = R.features['run_id'].as_string()
    q = session.query(run.label('run_id'), func.min(R.timestamp), func.max(R.timestamp),
                      func.count(R.id), func.max(R.risk_score)).filter(
        R.features['source'].as_string() == 'hardware', run.is_not(None), run != '')
    if current_run:
        q = q.filter(run != current_run)
    return [{'run_id': r, 'first_record_utc': start.isoformat(), 'last_record_utc': end.isoformat(),
             'assessment_count': count, 'peak_prototype_score': peak, 'historical_only': True}
            for r, start, end, count, peak in q.group_by(run).order_by(func.max(R.id).desc()).limit(3).all()]


def note(memory):
    if memory.get('status') != 'ready':
        return ('No sufficient contiguous, fresh hardware history for a trend estimate '
                f"({memory.get('status', 'unavailable')}). No simulated readings substituted.")
    parts = [f"{v['label']}: {v['initial_median']:.3f} → {v['recent_median']:.3f} (Δ {v['delta']:+.3f})"
             for v in memory['trends'].values()]
    return (f"Same-run memory: {memory['sample_count']} consecutive recorded assessments over "
            f"{memory['span_seconds']:.1f} s; first/last five-sample medians. " + '; '.join(parts) + '. ' + LIMIT)


def cloud_context(memory):
    """Only de-identified current-run aggregates; no previous runs, IDs or timestamps."""
    if memory.get('status') != 'ready':
        return None
    return {'sample_count': memory['sample_count'], 'span_seconds': memory['span_seconds'],
            'trends': memory['trends'], 'limitations': LIMIT}
