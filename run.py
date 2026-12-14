"""Convenience launcher so `python run.py` works without editable install."""

from __future__ import annotations

from pathlib import Path
import sys

SRC = Path(__file__).resolve().parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from xray_vision.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
