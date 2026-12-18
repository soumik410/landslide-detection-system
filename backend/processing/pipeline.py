"""Causal, per-session preprocessing shared by capture ingestion and live monitoring."""
import math
from collections import deque
from statistics import median, mean, pstdev
from processing.features import rate_of_change

SCHEMA_VERSION = 'v2-wet-high-relative-imu-20x5'
CAL_SAMPLES = 20
WINDOW = 5
MAX_DISTANCE = 150.0
MAX_DROPOUT = 3


def number(x, lo, hi):
    return isinstance(x, (float, int)) and not isinstance(x, bool) and math.isfinite(x) and lo <= x <= hi


class SensorPipeline:
    def __init__(self, interval=0.5):
        if interval <= 0:
            raise ValueError('Interval must be positive')
        self.interval = interval
        self.cal = []
        self.baseline = None
        self.last_distance = None
        self.missing = 0
        self.hist = {k: deque(maxlen=WINDOW) for k in ('moisture', 'rain', 'displacement', 'tilt', 'vibration')}
        self.distances = deque(maxlen=WINDOW)
        self.status = 'calibrating'

    def process(self, raw):
        if not isinstance(raw, dict) or not all(number(raw.get(k), 0, 1023) for k in ('moisture', 'rain')) or not all(number(raw.get(k), -40, 40) for k in ('ax','ay','az')) or not all(number(raw.get(k), -250, 250) for k in ('gx','gy','gz')):
            return self.invalid()
        a = [float(raw[k]) for k in ('ax','ay','az')]
        g = [float(raw[k]) for k in ('gx','gy','gz')]
        norm = math.sqrt(sum(x*x for x in a))
        if not 5 <= norm <= 15:
            return self.invalid()
        d = raw.get('dist_cm')
        fresh = number(d, 2, MAX_DISTANCE)
        if self.baseline is None:
            if fresh:
                self.cal.append((float(d), a, g))
            if len(self.cal) >= CAL_SAMPLES:
                self.baseline = (median(x[0] for x in self.cal), [median(x[1][i] for x in self.cal) for i in range(3)], [median(x[2][i] for x in self.cal) for i in range(3)])
                self.last_distance = self.baseline[0]
            self.status = 'calibrating'
            return None
        if fresh:
            self.last_distance = float(d)
            self.missing = 0
            self.distances.append(float(d))
        else:
            self.missing += 1
            if self.missing > MAX_DROPOUT:
                return self.invalid()
        dist = median(self.distances) if self.distances else self.last_distance
        base_d, base_a, bias = self.baseline
        cos = sum(x*y for x,y in zip(a,base_a))/(norm*math.sqrt(sum(x*x for x in base_a)))
        tilt = math.degrees(math.acos(max(-1, min(1, cos))))
        vibration = math.sqrt(sum((x-y)**2 for x,y in zip(g,bias)))
        values = {'moisture':raw['moisture']/1023*100,'rain':raw['rain']/1023*40,'displacement':abs(base_d-dist),'tilt':tilt,'vibration':vibration}
        for k,v in values.items(): self.hist[k].append(v)
        h = self.hist
        self.status = 'ready' if fresh else 'degraded_distance'
        return {
            'moisture_pct':round(mean(h['moisture']),4), 'rain_mm_hr':round(mean(h['rain']),4),
            'rain_wetness_pct':round(mean(h['rain'])*2.5,4), 'distance_cm':round(dist,3),
            'displacement_cm':round(mean(h['displacement']),4), 'tilt_deg':round(mean(h['tilt']),4),
            'vibration':round(mean(h['vibration']),4), 'vibration_std':round(pstdev(h['vibration']),4),
            'moisture_roc':rate_of_change(list(h['moisture']),self.interval),
            'rain_roc':rate_of_change(list(h['rain']),self.interval),
            'displacement_roc':rate_of_change(list(h['displacement']),self.interval),
            'distance_fresh':fresh, 'quality':self.status,
        }

    def invalid(self):
        self.status = 'invalid_frame' if self.baseline else 'calibrating'
        if self.baseline is None:
            self.cal.clear()
        for h in self.hist.values(): h.clear()
        self.distances.clear()
        return None
