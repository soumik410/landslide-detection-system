def run(f):
    return f"Relative tilt {f['tilt_deg']:.2f} degrees, displacement magnitude {f['displacement_cm']:.2f} cm, gyro residual {f['vibration']:.2f} degrees/s. These measurements cannot identify the cause of movement."
