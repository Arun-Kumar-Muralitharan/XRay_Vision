"""Unit tests for the synthetic signal simulator."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from xray_vision.ingest import SimulatedWlanSource


class TestSimulatedWlanSource(unittest.TestCase):
    def test_produces_valid_samples_and_manual_burst(self) -> None:
        with SimulatedWlanSource(base_rssi_dbm=-52.0, seed=7) as sim:
            s1 = sim.read_sample()
            self.assertEqual(s1.source, "simulator")
            self.assertLess(s1.rssi_dbm, -40.0)
            self.assertGreater(s1.rssi_dbm, -70.0)
            self.assertIsNotNone(s1.rtt_ms)
            sim.trigger_motion(duration_s=1.0)
            s2 = sim.read_sample()
            self.assertTrue(-65.0 < s2.rssi_dbm < -35.0)


if __name__ == "__main__":
    unittest.main()
