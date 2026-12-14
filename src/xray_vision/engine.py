"""Threaded sensing engine coordinating ingestion, DSP, and subscribers."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict
import queue
import threading
import time
from typing import Any

from xray_vision.config import RuntimeConfig
from xray_vision.dsp import MotionDetector
from xray_vision.ingest import (
    SignalSource,
    SignalSourceError,
    SimulatedWlanSource,
    WindowsWlanSource,
)
from xray_vision.models import MotionFrame


class SensingEngine:
    """Runs continuous sampling -> DSP -> motion event tracking in a background thread."""

    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config
        self._detector = MotionDetector(config)
        self._source: SignalSource | None = None
        self._source_mode: str = config.mode
        self._fallback_reason: str | None = None

        max_history = max(60, int(config.sample_rate_hz * 60))
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._events: deque[dict[str, Any]] = deque(maxlen=50)
        self._latest: dict[str, Any] | None = None

        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._active_motion_start: float | None = None
        self._active_motion_peak_z: float = 0.0

    def _build_source(self) -> SignalSource:
        if self.config.mode == "demo":
            self._source_mode = "demo"
            sim = SimulatedWlanSource()
            sim.open()
            return sim

        wlan = WindowsWlanSource(
            router_ip=self.config.router_ip,
            probe_enabled=self.config.probe_enabled,
            probe_timeout_ms=self.config.probe_timeout_ms,
            interface_query=self.config.interface_query,
        )
        try:
            wlan.open()
            self._source_mode = "live"
            self._fallback_reason = None
            return wlan
        except SignalSourceError as exc:
            if self.config.mode == "live":
                raise
            self._source_mode = "demo"
            self._fallback_reason = str(exc)
            sim = SimulatedWlanSource()
            sim.open()
            return sim

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._source = self._build_source()
        self._thread = threading.Thread(target=self._run_loop, name="xray-vision-engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._source is not None:
            self._source.close()
            self._source = None

    def _run_loop(self) -> None:
        interval = 1.0 / max(1.0, self.config.sample_rate_hz)
        next_tick = time.perf_counter()

        while not self._stop_event.is_set():
            if self._source is None:
                break
            try:
                sample = self._source.read_sample()
                with self._lock:
                    frame = self._detector.process(sample)
                    payload = frame.to_dict()
                    self._latest = payload
                    self._history.append(payload)
                    self._track_motion_event(frame)
                    subscribers = list(self._subscribers)
                self._broadcast(subscribers, payload)
            except SignalSourceError as exc:
                with self._lock:
                    self._fallback_reason = str(exc)
                time.sleep(0.5)

            next_tick += interval
            delay = next_tick - time.perf_counter()
            if delay > 0:
                self._stop_event.wait(delay)
            else:
                next_tick = time.perf_counter()

    def _track_motion_event(self, frame: MotionFrame) -> None:
        if frame.motion_detected:
            if self._active_motion_start is None:
                self._active_motion_start = frame.timestamp
                self._active_motion_peak_z = frame.z_score
            else:
                self._active_motion_peak_z = max(self._active_motion_peak_z, frame.z_score)
        elif self._active_motion_start is not None:
            duration = max(0.1, frame.timestamp - self._active_motion_start)
            self._events.appendleft(
                {
                    "started_at": self._active_motion_start,
                    "ended_at": frame.timestamp,
                    "duration_s": round(duration, 2),
                    "peak_z": round(self._active_motion_peak_z, 2),
                }
            )
            self._active_motion_start = None
            self._active_motion_peak_z = 0.0

    @staticmethod
    def _broadcast(subscribers: list[queue.Queue[dict[str, Any]]], payload: dict[str, Any]) -> None:
        for sub in subscribers:
            if sub.full():
                try:
                    sub.get_nowait()
                except queue.Empty:
                    pass
            try:
                sub.put_nowait(payload)
            except queue.Full:
                pass

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=128)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def recalibrate(self) -> None:
        with self._lock:
            self._detector.recalibrate()
            self._active_motion_start = None
            self._active_motion_peak_z = 0.0

    def set_threshold(self, z_threshold: float) -> float:
        clamped = max(1.0, min(15.0, float(z_threshold)))
        with self._lock:
            self.config.z_threshold = clamped
        return clamped

    def trigger_demo_motion(self) -> bool:
        if isinstance(self._source, SimulatedWlanSource):
            self._source.trigger_motion(duration_s=4.5)
            return True
        return False

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "source_mode": self._source_mode,
                "fallback_reason": self._fallback_reason,
                "config": asdict(self.config),
                "latest": self._latest,
                "history": list(self._history),
                "events": list(self._events),
            }
