"""Signal processing and motion detection modules."""

from xray_vision.dsp.detector import MotionDetector, WelfordStats
from xray_vision.dsp.filters import BandpassFilter, BiquadFilter, HampelFilter

__all__ = [
    "BandpassFilter",
    "BiquadFilter",
    "HampelFilter",
    "MotionDetector",
    "WelfordStats",
]
