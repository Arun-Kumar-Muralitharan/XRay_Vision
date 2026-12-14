"""Shared telemetry and motion detection data models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class SignalSample:
    """Single observation from a Wi-Fi sensing source."""

    timestamp: float
    rssi_dbm: float
    signal_quality: int = 0
    rtt_ms: float | None = None
    rx_rate_kbps: int = 0
    tx_rate_kbps: int = 0
    ssid: str = ""
    bssid: str = ""
    channel_mhz: int | None = None
    source: str = "unknown"
    # Optional Stage-2 subcarrier vector for CSI adapters.
    csi_amplitudes: list[float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MotionFrame:
    """Processed DSP output and motion decision for a single time step."""

    timestamp: float
    raw_rssi_dbm: float
    clean_rssi_dbm: float
    filtered_amplitude: float
    motion_energy: float
    baseline_mean: float
    baseline_std: float
    z_score: float
    motion_detected: bool
    state: str  # "calibrating", "idle", "motion"
    calibration_progress: float
    signal_quality: int = 0
    rtt_ms: float | None = None
    ssid: str = ""
    bssid: str = ""
    source: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
