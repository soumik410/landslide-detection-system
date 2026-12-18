"""
Generates a larger SYNTHETIC train/test dataset in the exact CSV format that collect_data.py writes, so you can
exercise the whole collect -> train -> evaluate path before you have enough real recordings.

  python -m training.make_train_test_data          # writes training/data/train/*.csv and training/data/test/*.csv
  python -m training.make_train_test_data --raw captures   # writes serial-style .txt captures + manifest.csv

!! The "physics" (how a failing slope looks) is INVENTED. A model trained on this proves the code works; it says
!! nothing about real slopes or your real sensors. Files are named DEMO_*.csv so the server never loads a model
!! trained from them. Replace with real sessions from `python -m training.collect_data` for the real model.

Labelling rule used (the one TRAINING.md suggests): label 1 from the first moment
    moisture >= 70 %  AND  (rain >= 50 %  OR  tilt >= 2 deg  OR  displacement >= 2 cm)
using the noise-free underlying values, so the label flips when conditions become dangerous (early warning),
not when the slope visibly fails.

Test sessions use different random seeds and slightly milder hazards than train, so the test score is a bit
harder -- but both come from the same generator, so it is still NOT an independent validation.
"""
import math
import os
import random

from training.collect_data import DATA_DIR, frames_to_rows, write_csv

INTERVAL = 0.5          # seconds between frames, matches the Arduino sketch
BASE_ACCEL = (-9.60, 0.55, -1.00)   # resting accelerometer values seen in your real capture (m/s^2)
GYRO_BIAS = (-1.70, 1.55, 1.40)     # resting gyro offsets seen in your real capture (deg/s)

MOIST_T, RAIN_T, TILT_T, DISP_T = 70.0, 50.0, 2.0, 2.0


def smooth(i, start, end, v0, v1):
    if i <= start:
        return v0
    if i >= end:
        return v1
    k = (i - start) / (end - start)
    return v0 + (v1 - v0) * (3 * k * k - 2 * k * k * k)


def pulses(rng, n, count, max_len):
    """Random short 'taps' (shake bursts) -> list of per-frame shake amount."""
    s = [0.0] * n
    for _ in range(count):
        start = rng.randrange(30, n - max_len - 1)
        for j in range(rng.randint(3, max_len)):
            s[start + j] = max(s[start + j], rng.uniform(0.3, 1.0))
    return s


def trajectory(kind, rng, n, mild):
    """Returns per-frame latent (moisture_pct, rain_pct, tilt_deg, disp_cm, shake)."""
    a, b = (0.75, 1.0) if not mild else (0.6, 0.85)       # hazard intensity scale
    traj = []
    s = [0.0] * n
    r0 = rng.randint(30, 80)                               # ramp start (after calibration)
    if kind == "rest_dry":
        m = lambda i: 0.5; ra = lambda i: 0.5; t = lambda i: 0.0; d = lambda i: 0.0
    elif kind == "wet_stable":
        mt = rng.uniform(35, 66)
        m = lambda i: smooth(i, r0, n - 40, 0.5, mt); ra = lambda i: rng.uniform(0, 1.5); t = lambda i: 0.0; d = lambda i: 0.0
    elif kind == "light_rain":
        rt, mt = rng.uniform(20, 45), rng.uniform(25, 55)
        m = lambda i: smooth(i, r0, n - 60, 0.5, mt); ra = lambda i: smooth(i, r0, r0 + 80, 0.5, rt); t = lambda i: 0.0; d = lambda i: 0.0
    elif kind == "handling_noise":
        s = pulses(rng, n, rng.randint(6, 12), 8)
        m = lambda i: 0.5; ra = lambda i: 0.5
        t = lambda i: 0.6 * s[i]; d = lambda i: 0.0
    elif kind == "saturated_still":           # soil soaked but nothing else going on: still label 0 by the rule
        mt = rng.uniform(72, 90)
        m = lambda i: smooth(i, r0, n - 80, 0.5, mt); ra = lambda i: rng.uniform(0, 3); t = lambda i: rng.uniform(0, 0.4); d = lambda i: 0.0
    elif kind == "failure_ramp":
        mt, rt = rng.uniform(75, 95) * (a + 0.0), rng.uniform(55, 90) * a
        tt, dt = rng.uniform(5, 14) * a, rng.uniform(4, 12) * a
        sh = rng.uniform(0.4, 1.2) * a
        e = n - 30
        m = lambda i: smooth(i, r0, e, 0.5, max(mt, 74)); ra = lambda i: smooth(i, r0 + 20, e, 0.5, rt)
        t = lambda i: smooth(i, r0 + 60, e, 0.0, tt); d = lambda i: smooth(i, r0 + 70, e, 0.0, dt)
        s = [sh * smooth(i, r0 + 60, e, 0, 1) for i in range(n)]
    elif kind == "tilt_after_soak":
        mt, tt = rng.uniform(72, 90), rng.uniform(5, 12) * a
        m = lambda i: smooth(i, r0, r0 + 100, 0.5, mt); ra = lambda i: rng.uniform(0, 3)
        t = lambda i: smooth(i, n // 2, n - 40, 0.0, tt); d = lambda i: 0.0
        s = [0.5 * smooth(i, n // 2, n - 40, 0, 1) for i in range(n)]
    elif kind == "disp_after_soak":
        mt, dt = rng.uniform(72, 90), rng.uniform(4, 10) * a
        m = lambda i: smooth(i, r0, r0 + 100, 0.5, mt); ra = lambda i: rng.uniform(0, 3)
        t = lambda i: 0.0; d = lambda i: smooth(i, n // 2, n - 40, 0.0, dt)
    elif kind == "rain_on_saturated":
        mt, rt = rng.uniform(72, 90), rng.uniform(55, 90) * a
        m = lambda i: smooth(i, r0, r0 + 100, 0.5, mt); ra = lambda i: smooth(i, n // 2, n // 2 + 80, 0.5, max(rt, 52))
        t = lambda i: 0.0; d = lambda i: 0.0
    else:
        raise ValueError(kind)
    for i in range(n):
        traj.append((m(i), ra(i), t(i), d(i), s[i]))
    return traj


def build_frames(name, kind, rng, mild):
    n = 480 if kind in ("rest_dry", "wet_stable", "light_rain", "handling_noise", "saturated_still") else 620
    traj = trajectory(kind, rng, n, mild)
    base_acc = tuple(v + rng.uniform(-0.1, 0.1) for v in BASE_ACCEL)
    bias = tuple(v + rng.uniform(-0.3, 0.3) for v in GYRO_BIAS)
    base_dist = rng.uniform(55, 65)
    dry_m, dry_r = rng.randint(3, 10), rng.randint(8, 16)
    frames, hazard_i = [], None
    for i, (mp, rp, tilt, disp, shake) in enumerate(traj):
        if hazard_i is None and mp >= MOIST_T and (rp >= RAIN_T or tilt >= TILT_T or disp >= DISP_T):
            hazard_i = i
        th = math.radians(tilt)
        ax = base_acc[0] * math.cos(th) - base_acc[1] * math.sin(th)
        ay = base_acc[0] * math.sin(th) + base_acc[1] * math.cos(th)
        dist = round(base_dist - disp + rng.gauss(0, 0.3), 2)
        u = rng.random()
        if u < 0.02:
            dist = None                      # dropout (sketch sends null)
        elif u < 0.035:
            dist = 257.9                     # far-wall echo, seen in your real capture
        frames.append({
            "moisture": int(max(0, dry_m + (mp / 100 * 1023 - dry_m) + rng.gauss(0, 3))),
            "rain": int(max(0, dry_r + (rp / 100 * 1023 - dry_r) + rng.gauss(0, 3))),
            "dist_cm": dist,
            "ax": round(ax + rng.gauss(0, 0.03 + 0.2 * shake), 4),
            "ay": round(ay + rng.gauss(0, 0.03 + 0.2 * shake), 4),
            "az": round(base_acc[2] + rng.gauss(0, 0.03 + 0.2 * shake), 4),
            "gx": round(bias[0] + rng.gauss(0, 0.05 + shake), 4),
            "gy": round(bias[1] + rng.gauss(0, 0.05 + shake), 4),
            "gz": round(bias[2] + rng.gauss(0, 0.05 + shake), 4),
        })
    safe_kinds = ("rest_dry", "wet_stable", "light_rain", "handling_noise", "saturated_still")
    if kind in safe_kinds:
        assert hazard_i is None, f"{name}: safe session met the hazard rule"
        return frames, None
    assert hazard_i is not None, f"{name}: hazard session never met the hazard rule"
    return frames, hazard_i * INTERVAL


def build_session(name, kind, rng, mild):
    frames, hz_t = build_frames(name, kind, rng, mild)
    label_fn = (lambda t: 0) if hz_t is None else (lambda t, h=hz_t: 1 if t >= h else 0)
    return frames_to_rows(frames, name, label_fn, INTERVAL)


def frame_to_line(f):
    """One frame in exactly the format the Arduino prints (ONBOARD_RISK 0: the nine sensor keys)."""
    dist = "null" if f["dist_cm"] is None else "%.2f" % f["dist_cm"]
    return ('{"moisture":%d,"rain":%d,"dist_cm":%s,"ax":%.4f,"ay":%.4f,"az":%.4f,"gx":%.4f,"gy":%.4f,"gz":%.4f}'
            % (f["moisture"], f["rain"], dist, f["ax"], f["ay"], f["az"], f["gx"], f["gy"], f["gz"]))


def main_raw(out_root):
    """Write serial-style capture files (.txt, one JSON frame per line) plus manifest.csv."""
    import csv
    manifest = []
    for split, (seed, mild, counts) in PLAN.items():
        rng = random.Random(seed)
        d = os.path.join(out_root, split)
        os.makedirs(d, exist_ok=True)
        for kind, k in counts.items():
            for j in range(k):
                name = f"DEMO_{split}_{kind}_{j + 1:02d}"
                frames, hz_t = build_frames(name, kind, rng, mild)
                with open(os.path.join(d, name + ".txt"), "w", newline="\n") as fh:
                    fh.write("\n".join(frame_to_line(f) for f in frames) + "\n")
                manifest.append({"split": split, "session": name, "file": f"{split}/{name}.txt",
                                 "label": 0 if hz_t is None else "", "hazard_from_seconds": "" if hz_t is None else hz_t})
        print(f"{split}: {sum(counts.values())} capture files -> {d}")
    with open(os.path.join(out_root, "manifest.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["split", "session", "file", "label", "hazard_from_seconds"])
        w.writeheader(); w.writerows(manifest)
    print("manifest ->", os.path.join(out_root, "manifest.csv"))


PLAN = {
    "train": (101, False, {"rest_dry": 3, "wet_stable": 3, "light_rain": 3, "handling_noise": 3, "saturated_still": 2,
                           "failure_ramp": 4, "tilt_after_soak": 3, "disp_after_soak": 3, "rain_on_saturated": 2}),
    "test": (202, True, {"rest_dry": 1, "wet_stable": 1, "light_rain": 1, "handling_noise": 2, "saturated_still": 1,
                         "failure_ramp": 2, "tilt_after_soak": 1, "disp_after_soak": 1, "rain_on_saturated": 2}),
}


def main():
    for split, (seed, mild, counts) in PLAN.items():
        rng = random.Random(seed)
        out_dir = os.path.join(DATA_DIR, split)
        total = haz = 0
        for kind, k in counts.items():
            for j in range(k):
                name = f"DEMO_{split}_{kind}_{j + 1:02d}"
                rows = build_session(name, kind, rng, mild)
                write_csv(rows, os.path.join(out_dir, name + ".csv"))
                total += len(rows); haz += sum(r["label"] for r in rows)
        n_files = sum(counts.values())
        print(f"{split}: {n_files} sessions, {total} rows, hazard rows {haz} ({haz / total:.0%}) -> {out_dir}")


if __name__ == "__main__":
    import sys
    if "--raw" in sys.argv:
        main_raw(sys.argv[sys.argv.index("--raw") + 1] if len(sys.argv) > sys.argv.index("--raw") + 1 else "captures")
    else:
        main()
