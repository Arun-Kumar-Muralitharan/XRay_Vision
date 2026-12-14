"""Unit tests for DSP filters and adaptive motion detection."""

from __future__ import annotations

import math
from pathlib import Path
import random
import sys
import unittest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from xray_vision.config import RuntimeConfig
from xray_vision.dsp import BandpassFilter, HampelFilter, MotionDetector
from xray_vision.models import SignalSample


class TestHampelFilter(unittest.TestCase):
    def test_suppresses_single_outlier_spike(self) -> None:
        filt = HampelFilter(window_size=7, n_sigma=3.0)
        baseline = [-55.0, -55.2, -54.9, -55.1, -55.0, -55.3]
        for val in baseline:
            filt.update(val)
        cleaned = filt.update(-20.0)
        self.assertLess(abs(cleaned - (-55.05)), 0.5)

    def test_preserves_small_quantized_step_when_mad_is_zero(self) -> None:
        filt = HampelFilter(window_size=5, n_sigma=3.0)
        for _ in range(4):
            filt.update(-60.0)
        self.assertEqual(filt.update(-59.0), -59.0)


class TestBandpassFilter(unittest.TestCase):
    def test_rejects_dc_and_passes_walking_frequency(self) -> None:
        fs = 20.0
        bp = BandpassFilter(sample_rate_hz=fs, low_hz=0.3, high_hz=5.0)
        # Constant DC signal should settle near 0.
        dc_outputs = [bp.update(-55.0) for _ in range(80)]
        self.assertAlmostEqual(dc_outputs[-1], 0.0, places=4)

        bp.reset()
        # 1.5 Hz sine wave lies cleanly inside [0.3, 5.0] Hz passband.
        sine_outputs = [
            bp.update(-55.0 + 2.0 * math.sin(2.0 * math.pi * 1.5 * (i / fs)))
            for i in range(100)
        ]
        peak = max(abs(v) for v in sine_outputs[-40:])
        self.assertGreater(peak, 1.4)


class TestMotionDetector(unittest.TestCase):
    def test_calibrates_then_detects_motion_burst(self) -> None:
        cfg = RuntimeConfig(
            sample_rate_hz=20.0,
            calibration_seconds=3.0,
            window_seconds=1.0,
            z_threshold=3.0,
        )
        detector = MotionDetector(cfg)
        rng = random.Random(42)

        # 3.5 seconds of quiet room (calibration = 3.0s = 60 samples).
        quiet_frames = []
        for i in range(80):
            sample = SignalSample(
                timestamp=1000.0 + i * 0.05,
                rssi_dbm=-55.0 + rng.gauss(0.0, 0.15),
            )
            quiet_frames.append(detector.process(sample))

        self.assertEqual(quiet_frames[0].state, "calibrating")
        self.assertEqual(quiet_frames[-1].state, "idle")
        self.assertFalse(any(f.motion_detected for f in quiet_frames[60:]))

        # Inject a 2-second walking disturbance at 1.5 Hz.
        motion_frames = []
        for j in range(40):
            t = 1004.0 + j * 0.05
            rssi = -55.0 + 3.0 * math.sin(2.0 * math.pi * 1.5 * (j * 0.05))
            motion_frames.append(detector.process(SignalSample(timestamp=t, rssi_dbm=rssi)))

        self.assertTrue(any(f.motion_detected for f in motion_frames))
        self.assertTrue(any(f.state == "motion" for f in motion_frames))

    def test_handles_csi_subcarrier_hook(self) -> None:
        cfg = RuntimeConfig(sample_rate_hz=20.0, calibration_seconds=1.0, window_seconds=0.5)
        detector = MotionDetector(cfg)
        for i in range(30):
            frame = detector.process(
                SignalSample(
                    timestamp=10.0 + i * 0.05,
                    rssi_dbm=-60.0,
                    csi_amplitudes=[10.0, 10.2, 9.8],
                )
            )
        self.assertAlmostEqual(frame.raw_rssi_dbm, 10.0, places=3)


if __name__ == "__main__":
    unittest.main()
