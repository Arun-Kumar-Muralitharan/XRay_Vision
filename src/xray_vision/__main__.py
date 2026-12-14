"""CLI entry point for XRay_Vision Stage 1."""

from __future__ import annotations

import argparse
import threading
import webbrowser

from xray_vision.config import RuntimeConfig
from xray_vision.engine import SensingEngine
from xray_vision.ui import DashboardServer


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="xray-vision",
        description="Wi-Fi motion sensing monitor for TP-Link Archer C5 + Windows laptop.",
    )
    parser.add_argument("--router-ip", default="192.168.0.1", help="Router IP for active RTT/UDP probing.")
    parser.add_argument("--rate", type=float, default=20.0, help="Sampling rate in Hz (default: 20).")
    parser.add_argument("--calibration", type=float, default=8.0, help="Quiet baseline duration in seconds.")
    parser.add_argument("--threshold", type=float, default=3.5, help="Motion trigger Z-score threshold.")
    parser.add_argument("--host", default="127.0.0.1", help="Dashboard bind host (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8765, help="Dashboard port (default: 8765).")
    parser.add_argument(
        "--mode",
        choices=("auto", "live", "demo"),
        default="auto",
        help="'live' requires Windows WLAN access, 'demo' simulates motion, 'auto' falls back to demo.",
    )
    parser.add_argument("--interface", default=None, help="Substring of Windows Wi-Fi adapter name.")
    parser.add_argument("--no-probe", action="store_true", help="Disable active ICMP/UDP router probes.")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = RuntimeConfig(
        router_ip=args.router_ip,
        sample_rate_hz=args.rate,
        probe_enabled=not args.no_probe,
        calibration_seconds=args.calibration,
        z_threshold=args.threshold,
        host=args.host,
        port=args.port,
        mode=args.mode,
        interface_query=args.interface,
    )

    engine = SensingEngine(config)
    engine.start()

    server = DashboardServer((config.host, config.port), engine)
    url = f"http://{config.host}:{server.server_port}"
    snap = engine.snapshot()
    print(f"XRay_Vision running at {url} (mode={snap['source_mode']})")
    if snap["fallback_reason"]:
        print(f"Live WLAN unavailable, using simulator: {snap['fallback_reason']}")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down XRay_Vision...")
    finally:
        server.shutdown()
        server.server_close()
        engine.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
