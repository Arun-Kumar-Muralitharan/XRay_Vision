"""Motion energy calculation, baseline calibration, and hysteresis thresholding."""

from __future__ import annotations

from collections import deque
import math

from xray_vision.config import RuntimeConfig
from xray_vision.dsp.filters import BandpassFilter, HampelFilter
from xray_vision.models import MotionFrame, SignalSample


class WelfordStats:
    """Incremental mean and standard deviation accumulator."""

    def __init__(self) -> None:
        self.count = 0
        self.mean = 0.0
        self._m2 = 0.0

    def update(self, value: float) -> None:
        self.count += 1
        delta = value - self.mean
        self.mean += delta / self.count
        delta2 = value - self.mean
        self._m2 += delta * delta2

    @property
    def std(self) -> float:
        if self.count < 2:
            return 0.0
        return math.sqrt(self._m2 / (self.count - 1))

    def reset(self) -> None:
        self.count = 0
        self.mean = 0.0
        self._m2 = 0.0


class MotionDetector:
    """Processes incoming SignalSamples into calibrated motion decisions."""

    def __init__(self, config: RuntimeConfig, min_baseline_std: float = 0.05) -> None:
        self._cfg = config
        self._min_baseline_std = min_baseline_std

        window_samples = max(4, int(round(config.window_seconds * config.sample_rate_hz)))
        self._energy_window: deque[float] = deque(maxlen=window_samples)

        self._hampel = HampelFilter(
            window_size=config.hampel_window,
            n_sigma=config.hampel_sigma,
        )
        self._bandpass = BandpassFilter(
            sample_rate_hz=config.sample_rate_hz,
            low_hz=config.bandpass_low_hz,
            high_hz=config.bandpass_high_hz,
        )

        self._calib_target = max(10, int(round(config.calibration_seconds * config.sample_rate_hz)))
        self._warmup_skip = min(10, self._calib_target // 4)
        self._calib_seen = 0
        self._baseline_stats = WelfordStats()

        self._calibrated = False
        self._baseline_mean = 0.0
        self._baseline_std = min_baseline_std
        self._motion_detected = False

    def recalibrate(self) -> None:
        """Restart empty-room baseline calibration without dropping filter continuity."""
        self._calib_seen = 0
        self._baseline_stats.reset()
        self._calibrated = False
        self._baseline_mean = 0.0
        self._baseline_std = self._min_baseline_std
        self._motion_detected = False

    def reset(self) -> None:
        """Full reset including filter state."""
        self._hampel.reset()
        self._bandpass.reset()
        self._energy_window.clear()
        self.recalibrate()

    def process(self, sample: SignalSample) -> MotionFrame:
        # Stage 2 CSI hook: average subcarrier amplitude if present, else use RSSI.
        raw_signal = (
            sum(sample.csi_amplitudes) / len(sample.csi_amplitudes)
            if sample.csi_amplitudes
            else sample.rssi_dbm
        )

        clean_signal = self._hampel.update(raw_signal)
        filtered = self._bandpass.update(clean_signal)

        self._energy_window.append(filtered * filtered)
        motion_energy = math.sqrt(sum(self._energy_window) / len(self._energy_window))

        if not self._calibrated:
            self._calib_seen += 1
            if self._calib_seen > self._warmup_skip:
                self._baseline_stats.update(motion_energy)

            progress = min(1.0, self._calib_seen / self._calib_target)
            if self._calib_seen >= self._calib_target:
                self._calibrated = True
                self._baseline_mean = self._baseline_stats.mean
                self._baseline_std = max(self._min_baseline_std, self._baseline_stats.std)
                progress = 1.0

            return MotionFrame(
                timestamp=sample.timestamp,
                raw_rssi_dbm=raw_signal,
                clean_rssi_dbm=clean_signal,
                filtered_amplitude=filtered,
                motion_energy=motion_energy,
                baseline_mean=self._baseline_stats.mean,
                baseline_std=max(self._min_baseline_std, self._baseline_stats.std),
                z_score=0.0,
                motion_detected=False,
                state="calibrating",
                calibration_progress=progress,
                signal_quality=sample.signal_quality,
                rtt_ms=sample.rtt_ms,
                ssid=sample.ssid,
                bssid=sample.bssid,
                source=sample.source,
            )

        z_score = (motion_energy - self._baseline_mean) / self._baseline_std

        if self._motion_detected:
            if z_score < self._cfg.z_threshold * self._cfg.hysteresis_ratio:
                self._motion_detected = False
        else:
            if z_score >= self._cfg.z_threshold:
                self._motion_detected = True

        # Slowly adapt baseline when the environment is quiet.
        if not self._motion_detected:
            alpha = 0.002
            diff = motion_energy - self._baseline_mean
            self._baseline_mean += alpha * diff
            var = self._baseline_std * self._baseline_std
            var = (1.0 - alpha) * var + alpha * (diff * diff)
            self._baseline_std = max(self._min_baseline_std, math.sqrt(var))

        state = "motion" if self._motion_detected else "idle"
        return MotionFrame(
            timestamp=sample.timestamp,
            raw_rssi_dbm=raw_signal,
            clean_rssi_dbm=clean_signal,
            filtered_amplitude=filtered,
            motion_energy=motion_energy,
            baseline_mean=self._baseline_mean,
            baseline_std=self._baseline_std,
            z_score=z_score,
            motion_detected=self._motion_detected,
            state=state,
            calibration_progress=1.0,
            signal_quality=sample.signal_quality,
            rtt_ms=sample.rtt_ms,
            ssid=sample.ssid,
            bssid=sample.bssid,
            source=sample.source,
        )
