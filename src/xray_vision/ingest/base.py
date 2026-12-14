"""Base interface for Wi-Fi signal ingestion sources."""

from __future__ import annotations

from abc import ABC, abstractmethod

from xray_vision.models import SignalSample


class SignalSourceError(RuntimeError):
    """Raised when a signal ingestion source cannot be initialized or read."""


class SignalSource(ABC):
    """Abstract base class for live and simulated Wi-Fi signal sources."""

    name: str = "base"

    @abstractmethod
    def open(self) -> None:
        """Acquire OS handles or resources needed for sampling."""

    @abstractmethod
    def read_sample(self) -> SignalSample:
        """Read a single Wi-Fi signal sample."""

    @abstractmethod
    def close(self) -> None:
        """Release OS handles or resources."""

    def __enter__(self) -> SignalSource:
        self.open()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
