"""Zero-dependency HTTP + SSE server for the XRay_Vision dashboard."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
from typing import Any

from xray_vision.engine import SensingEngine

STATIC_DIR = Path(__file__).parent / "static"


class DashboardServer(ThreadingHTTPServer):
    """ThreadingHTTPServer holding a reference to the SensingEngine."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], engine: SensingEngine) -> None:
        self.engine = engine
        super().__init__(server_address, DashboardHandler)


class DashboardHandler(BaseHTTPRequestHandler):
    """Serves the dashboard UI, REST controls, and live SSE telemetry."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def handle(self) -> None:
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/" or path == "/index.html":
            html_bytes = (STATIC_DIR / "index.html").read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if path == "/api/state":
            self._send_json(HTTPStatus.OK, self.server.engine.snapshot())  # type: ignore[attr-defined]
            return

        if path == "/api/events":
            self._handle_sse()
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        engine: SensingEngine = self.server.engine  # type: ignore[attr-defined]

        if path == "/api/calibrate":
            engine.recalibrate()
            self._send_json(HTTPStatus.OK, {"status": "recalibrating"})
            return

        if path == "/api/threshold":
            try:
                body = self._read_json_body()
                value = float(body["z_threshold"])
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Expected JSON {\"z_threshold\": number}"})
                return
            updated = engine.set_threshold(value)
            self._send_json(HTTPStatus.OK, {"z_threshold": updated})
            return

        if path == "/api/simulate-motion":
            ok = engine.trigger_demo_motion()
            if not ok:
                self._send_json(
                    HTTPStatus.CONFLICT,
                    {"error": "Simulation trigger is only available in demo mode."},
                )
                return
            self._send_json(HTTPStatus.OK, {"status": "triggered"})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def _handle_sse(self) -> None:
        engine: SensingEngine = self.server.engine  # type: ignore[attr-defined]
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        sub = engine.subscribe()
        try:
            while True:
                try:
                    frame = sub.get(timeout=5.0)
                    msg = f"data: {json.dumps(frame)}\n\n".encode("utf-8")
                except queue.Empty:
                    msg = b": keep-alive\n\n"
                self.wfile.write(msg)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            engine.unsubscribe(sub)
