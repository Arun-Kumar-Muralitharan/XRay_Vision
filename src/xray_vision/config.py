"""Configuration dataclasses for XRay_Vision."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class RuntimeConfig:
    """Runtime settings for signal ingestion, DSP, and dashboard hosting."""

    router_ip: str = "192.168.0.1"
    sample_rate_hz: float = 20.0
    probe_enabled: bool = True
    probe_timeout_ms: int = 200
    window_seconds: float = 2.0
    calibration_seconds: float = 8.0
    z_threshold: float = 3.5
    hysteresis_ratio: float = 0.7
    hampel_window: int = 7
    hampel_sigma: float = 3.0
    bandpass_low_hz: float = 0.3
    bandpass_high_hz: float = 5.0
    host: str = "127.0.0.1"
    port: int = 8765
    mode: str = "auto"  # "auto", "live", or "demo"
    interface_query: str | None = None
