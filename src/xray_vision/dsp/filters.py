"""Pure-Python digital signal processing filters for Wi-Fi telemetry."""

from __future__ import annotations

from collections import deque
import math
from statistics import median


class HampelFilter:
    """Online Hampel filter that suppresses isolated spike outliers."""

    def __init__(self, window_size: int = 7, n_sigma: float = 3.0, zero_mad_jump_limit: float = 12.0) -> None:
        if window_size < 3:
            raise ValueError("window_size must be at least 3")
        self._window: deque[float] = deque(maxlen=window_size)
        self._n_sigma = n_sigma
        self._zero_mad_jump_limit = zero_mad_jump_limit

    def update(self, value: float) -> float:
        self._window.append(value)
        if len(self._window) < 3:
            return value

        med = median(self._window)
        mad = median(abs(x - med) for x in self._window)
        if mad <= 0.0:
            # Quantized integer RSSI often produces identical neighbors (MAD == 0);
            # preserve realistic 1-3 dB steps and only clamp extreme driver glitches.
            return med if abs(value - med) > self._zero_mad_jump_limit else value

        sigma = 1.4826 * mad
        if abs(value - med) > self._n_sigma * sigma:
            return med
        return value

    def reset(self) -> None:
        self._window.clear()


class BiquadFilter:
    """Second-order IIR biquad filter (Direct Form II Transposed)."""

    def __init__(self, b0: float, b1: float, b2: float, a1: float, a2: float) -> None:
        self.b0 = b0
        self.b1 = b1
        self.b2 = b2
        self.a1 = a1
        self.a2 = a2
        self._z1 = 0.0
        self._z2 = 0.0

    @classmethod
    def butterworth_lowpass(cls, sample_rate_hz: float, cutoff_hz: float) -> BiquadFilter:
        cutoff = max(0.01, min(cutoff_hz, 0.45 * sample_rate_hz))
        w0 = 2.0 * math.pi * cutoff / sample_rate_hz
        cos_w0 = math.cos(w0)
        alpha = math.sin(w0) / math.sqrt(2.0)  # Q = 1/sqrt(2) for 2nd-order Butterworth

        b0 = (1.0 - cos_w0) * 0.5
        b1 = 1.0 - cos_w0
        b2 = (1.0 - cos_w0) * 0.5
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
        return cls(b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)

    @classmethod
    def butterworth_highpass(cls, sample_rate_hz: float, cutoff_hz: float) -> BiquadFilter:
        cutoff = max(0.01, min(cutoff_hz, 0.45 * sample_rate_hz))
        w0 = 2.0 * math.pi * cutoff / sample_rate_hz
        cos_w0 = math.cos(w0)
        alpha = math.sin(w0) / math.sqrt(2.0)

        b0 = (1.0 + cos_w0) * 0.5
        b1 = -(1.0 + cos_w0)
        b2 = (1.0 + cos_w0) * 0.5
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
        return cls(b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)

    def update(self, x: float) -> float:
        y = self.b0 * x + self._z1
        self._z1 = self.b1 * x - self.a1 * y + self._z2
        self._z2 = self.b2 * x - self.a2 * y
        return y

    def reset(self) -> None:
        self._z1 = 0.0
        self._z2 = 0.0


class BandpassFilter:
    """Cascaded Butterworth high-pass + low-pass filter for motion frequencies."""

    def __init__(self, sample_rate_hz: float, low_hz: float = 0.3, high_hz: float = 5.0) -> None:
        if low_hz <= 0 or high_hz <= low_hz:
            raise ValueError("Require 0 < low_hz < high_hz")
        self._hp = BiquadFilter.butterworth_highpass(sample_rate_hz, low_hz)
        self._lp = BiquadFilter.butterworth_lowpass(sample_rate_hz, high_hz)
        self._initialized = False
        self._dc_anchor = 0.0

    def update(self, x: float) -> float:
        # Subtract initial value to avoid a huge step transient at t=0.
        if not self._initialized:
            self._dc_anchor = x
            self._initialized = True
        centered = x - self._dc_anchor
        return self._lp.update(self._hp.update(centered))

    def reset(self) -> None:
        self._hp.reset()
        self._lp.reset()
        self._initialized = False
        self._dc_anchor = 0.0
