import unittest
from hardware.sensor_health import SensorHealth

FRAME = dict(rain=100, moisture=200, dist_cm=60, ax=0, ay=0, az=9.8, gx=0, gy=0, gz=0)

class SensorHealthTests(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.health = SensorHealth(clock=lambda: self.t)
    def observe(self, raw=FRAME, packet=True, mode='hardware', run='a', state='ready'):
        self.health.observe(mode=mode, run_id=run, packet=('time', b'frame') if packet else None, raw=raw, state=state)
    def snapshot(self, mode='hardware', run='a', state='ready'):
        return self.health.snapshot(mode=mode, run_id=run, state=state)
    def test_disconnected_and_no_frames(self):
        self.assertEqual(self.snapshot(state='waiting_for_hardware')['stream'], 'disconnected')
        self.assertEqual(self.snapshot()['stream'], 'waiting_for_frames')
    def test_live_frame(self):
        self.observe(); result=self.snapshot()
        self.assertEqual(result['stream'], 'receiving'); self.assertEqual(result['frames_seen'], 1)
        self.assertTrue(all(x['status']=='plausible' for x in result['sensors'].values()))
    def test_excludes_simulation(self):
        self.observe(mode='simulation'); self.assertEqual(self.snapshot()['frames_seen'],0)
        self.assertEqual(self.snapshot(mode='simulation')['stream'],'not_hardware_mode')
    def test_invalid_and_missing(self):
        self.observe(dict(FRAME, dist_cm=257, moisture=None, gx='bad', ax=True),state='invalid_frame')
        r=self.snapshot(); s=r['sensors']
        self.assertEqual(s['ultrasonic']['status'],'out_of_range'); self.assertEqual(s['soil']['status'],'missing')
        self.assertEqual(s['gyroscope']['status'],'out_of_range'); self.assertEqual(s['accelerometer']['status'],'out_of_range')
        self.assertEqual(r['pipeline_invalid_frames'],1)
    def test_malformed(self):
        self.observe(None,state='invalid_frame'); r=self.snapshot()
        self.assertEqual(r['malformed_frames'],1); self.assertEqual(r['sensors']['soil']['status'],'unknown')
    def test_stale_and_new_session(self):
        self.observe(); self.t=6
        self.assertEqual(self.snapshot()['stream'],'stale'); self.assertEqual(self.snapshot()['sensors']['rain']['status'],'unknown')
        self.observe(run='b'); self.assertEqual(self.snapshot(run='b')['frames_seen'],1)
    def test_constant_is_advisory(self):
        for t in range(32):
            self.t=t; self.observe()
        s=self.snapshot()['sensors']['rain']; self.assertTrue(s['unchanged_advisory']); self.assertEqual(s['status'],'plausible')
        self.observe(dict(FRAME,rain=101)); self.assertFalse(self.snapshot()['sensors']['rain']['unchanged_advisory'])
    def test_rail_and_recovery(self):
        self.observe(dict(FRAME,rain=0,dist_cm=None)); self.assertEqual(self.snapshot()['sensors']['rain']['status'],'at_limit')
        self.observe(); s=self.snapshot()['sensors']['ultrasonic']; self.assertEqual(s['invalid_frames'],1); self.assertEqual(s['consecutive_invalid'],0)
    def test_no_packet_not_a_fault(self):
        self.observe(); self.observe(None,packet=False); self.assertEqual(self.snapshot()['frames_seen'],1)
    def test_acceleration_norm_and_nonfinite(self):
        self.observe(dict(FRAME,az=0,rain=float('nan'))); s=self.snapshot()['sensors']; self.assertEqual(s['accelerometer']['status'],'out_of_range'); self.assertEqual(s['rain']['status'],'out_of_range')

if __name__=='__main__': unittest.main()
