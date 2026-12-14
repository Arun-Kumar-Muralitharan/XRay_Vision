"""Synthetic Wi-Fi RSSI simulator for offline testing and UI demos."""

from __future__ import annotations

import math
import random
import time

from xray_vision.ingest.base import SignalSource
from xray_vision.models import SignalSample


class SimulatedWlanSource(SignalSource):
    """Generates realistic RSSI + RTT streams with periodic human-walk disturbances."""

    name = "simulator"

    def __init__(
        self,
        base_rssi_dbm: float = -54.0,
        seed: int | None = None,
        burst_period_s: float = 18.0,
        burst_duration_s: float = 5.0,
    ) -> None:
        self._base_rssi = base_rssi_dbm
        self._rng = random.Random(seed)
        self._burst_period_s = burst_period_s
        self._burst_duration_s = burst_duration_s
        self._start_time = 0.0
        self._manual_motion_until = 0.0

    def open(self) -> None:
        self._start_time = time.monotonic()

    def trigger_motion(self, duration_s: float = 4.0) -> None:
        """Inject an on-demand walking disturbance from the UI or tests."""
        self._manual_motion_until = time.monotonic() + duration_s

    def read_sample(self) -> SignalSample:
        mono = time.monotonic()
        elapsed = mono - self._start_time
        now = time.time()

        # Slow thermal/environmental drift + ambient receiver noise.
        drift = 0.35 * math.sin(2.0 * math.pi * 0.03 * elapsed)
        noise = self._rng.gauss(0.0, 0.22)

        # Periodic walking disturbance (multipath fading around 1.2–2.4 Hz) after initial calibration.
        phase_in_cycle = elapsed % self._burst_period_s
        auto_burst = elapsed > 9.0 and phase_in_cycle < self._burst_duration_s
        manual_burst = mono < self._manual_motion_until

        disturbance = 0.0
        rtt_spike = 0.0
        if auto_burst or manual_burst:
            envelope = 1.0 if manual_burst else math.sin(math.pi * phase_in_cycle / self._burst_duration_s)
            disturbance = envelope * (
                2.8 * math.sin(2.0 * math.pi * 1.45 * elapsed)
                + 1.3 * math.sin(2.0 * math.pi * 2.6 * elapsed + 0.7)
                + self._rng.gauss(0.0, 0.65)
            )
            rtt_spike = abs(disturbance) * 0.9

        rssi = round(self._base_rssi + drift + noise + disturbance, 2)
        quality = max(0, min(100, int(round((rssi + 100.0) * 2.0))))
        rtt = round(1.8 + abs(self._rng.gauss(0.0, 0.35)) + rtt_spike, 3)

        return SignalSample(
            timestamp=now,
            rssi_dbm=rssi,
            signal_quality=quality,
            rtt_ms=rtt,
            rx_rate_kbps=144400,
            tx_rate_kbps=144400,
            ssid="Archer_C5_Demo",
            bssid="c0:25:e9:00:00:01",
            channel_mhz=6,
            source="simulator",
        )

    def close(self) -> None:
        return None
