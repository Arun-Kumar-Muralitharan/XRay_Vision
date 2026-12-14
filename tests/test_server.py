"""Integration test for SensingEngine and DashboardServer HTTP/SSE endpoints."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import time
import unittest
from urllib.request import ProxyHandler, Request, build_opener

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from xray_vision.config import RuntimeConfig
from xray_vision.engine import SensingEngine
from xray_vision.ui import DashboardServer


class TestDashboardServer(unittest.TestCase):
    def test_http_endpoints_and_sse_stream(self) -> None:
        opener = build_opener(ProxyHandler({}))
        cfg = RuntimeConfig(
            mode="demo",
            sample_rate_hz=25.0,
            calibration_seconds=1.0,
            window_seconds=0.5,
            host="127.0.0.1",
            port=0,
        )
        engine = SensingEngine(cfg)
        engine.start()
        server = DashboardServer(("127.0.0.1", 0), engine)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            time.sleep(0.25)

            # 1. Dashboard HTML loads.
            with opener.open(f"{base_url}/", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("XRay_Vision", html)

            # 2. State JSON returns live frames.
            with opener.open(f"{base_url}/api/state", timeout=3) as resp:
                state = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(state["source_mode"], "demo")
                self.assertIsNotNone(state["latest"])
                self.assertGreater(len(state["history"]), 0)

            # 3. Threshold update works.
            req = Request(
                f"{base_url}/api/threshold",
                data=json.dumps({"z_threshold": 4.5}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=3) as resp:
                updated = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(updated["z_threshold"], 4.5)

            # 4. Simulate motion and recalibrate endpoints respond cleanly.
            sim_req = Request(f"{base_url}/api/simulate-motion", data=b"", method="POST")
            with opener.open(sim_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)

            cal_req = Request(f"{base_url}/api/calibrate", data=b"", method="POST")
            with opener.open(cal_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)

            # 5. SSE stream emits valid JSON frame.
            with opener.open(f"{base_url}/api/events", timeout=3) as resp:
                line = resp.readline().decode("utf-8").strip()
                self.assertTrue(line.startswith("data: "), f"Unexpected SSE line: {line!r}")
                frame = json.loads(line.removeprefix("data: "))
                self.assertIn("motion_energy", frame)
        finally:
            server.shutdown()
            server.server_close()
            engine.stop()


if __name__ == "__main__":
    unittest.main()
