"""Read-only live frame diagnostics; not a physical sensor self-test."""
import math
import time
from threading import Lock

STALE_SECONDS = 5.0
UNCHANGED_SECONDS = 30.0
GROUPS = {
    'rain': (('rain', 0, 1023),),
    'soil': (('moisture', 0, 1023),),
    'ultrasonic': (('dist_cm', 2, 150),),
    'accelerometer': tuple((k, -40, 40) for k in ('ax', 'ay', 'az')),
    'gyroscope': tuple((k, -250, 250) for k in ('gx', 'gy', 'gz')),
}


def inspect_group(raw, name):
    specs = GROUPS[name]
    if not isinstance(raw, dict):
        return 'unknown', 'No valid JSON object', None
    missing = [k for k, _, _ in specs if raw.get(k) is None]
    if missing:
        return 'missing', ', '.join(missing) + ' missing or null', None
    invalid = [k for k, lo, hi in specs if not (isinstance(raw[k], (int, float)) and not isinstance(raw[k], bool) and math.isfinite(raw[k]) and lo <= raw[k] <= hi)]
    if invalid:
        return 'out_of_range', ', '.join(invalid) + ' outside model input range or nonnumeric', None
    values = tuple(raw[k] for k, _, _ in specs)
    if name == 'accelerometer' and not 5 <= math.sqrt(sum(v*v for v in values)) <= 15:
        return 'out_of_range', 'Acceleration magnitude outside pipeline acceptance range (5–15 m/s²)', None
    if name in ('rain', 'soil') and values[0] in (0, 1023):
        return 'at_limit', 'ADC at rail; may be genuine or a wiring/saturation issue', values
    return 'plausible', 'Within pipeline input limits; physical accuracy unverified', values


class SensorHealth:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = Lock()
        self._reset(None)

    def _reset(self, run_id):
        self.run_id = run_id
        self.last_frame = None
        self.total = self.malformed = self.rejected = 0
        self.groups = {name: {'status': 'unknown', 'detail': 'No hardware frame yet', 'invalid_frames': 0, 'consecutive_invalid': 0, 'values': None, 'unchanged_since': None} for name in GROUPS}

    def observe(self, *, mode, run_id, packet, raw, state):
        if mode != 'hardware':
            return
        with self.lock:
            if run_id != self.run_id:
                self._reset(run_id)
            if packet is None:
                return
            now = self.clock()
            if self.last_frame is not None and now - self.last_frame >= STALE_SECONDS:
                for info in self.groups.values():
                    info.update(values=None, unchanged_since=None, consecutive_invalid=0)
            self.last_frame = now
            self.total += 1
            if not isinstance(raw, dict):
                self.malformed += 1
            if state == 'invalid_frame':
                self.rejected += 1
            for name, info in self.groups.items():
                result, detail, values = inspect_group(raw, name)
                if values is None:
                    info['invalid_frames'] += 1
                    info['consecutive_invalid'] += 1
                    info['unchanged_since'] = None
                else:
                    info['consecutive_invalid'] = 0
                    if values != info['values'] or info['unchanged_since'] is None:
                        info['unchanged_since'] = now
                info.update(status=result, detail=detail, values=values)

    def snapshot(self, *, mode, run_id, state, port=None, detail=None):
        with self.lock:
            now = self.clock()
            if run_id != self.run_id:
                self._reset(run_id)
            age = None if self.last_frame is None else max(0.0, now-self.last_frame)
            if mode != 'hardware':
                stream = 'not_hardware_mode'
            elif state in ('waiting_for_hardware', 'stopped'):
                stream = 'disconnected'
            elif age is None:
                stream = 'waiting_for_frames'
            elif age >= STALE_SECONDS or state == 'waiting_for_frames':
                stream = 'stale'
            else:
                stream = 'receiving'
            sensors = {}
            for name, info in self.groups.items():
                result = info['status'] if stream == 'receiving' else 'unknown'
                unchanged = (stream == 'receiving' and info['unchanged_since'] is not None and now-info['unchanged_since'] >= UNCHANGED_SECONDS)
                sensors[name] = {'status': result, 'detail': info['detail'] if stream == 'receiving' else 'No current hardware frame', 'invalid_frames': info['invalid_frames'], 'consecutive_invalid': info['consecutive_invalid'], 'unchanged_advisory': unchanged}
            return {'source': mode, 'run_id': run_id, 'stream': stream, 'pipeline_state': state, 'serial_port': port, 'serial_detail': detail, 'last_frame_age_s': round(age, 3) if age is not None else None, 'frames_seen': self.total, 'malformed_frames': self.malformed, 'pipeline_invalid_frames': self.rejected, 'sensors': sensors, 'prototype_only': True, 'limitations': 'Range checks only; constant readings may be normal, and valid-looking readings do not prove sensor health. Not a landslide or safety assessment.'}


sensor_health = SensorHealth()
