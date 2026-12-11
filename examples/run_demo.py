"""Run the sanitized BLOCK and PASS demonstrations."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from orca_governor.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["demo", "--root", str(ROOT)]))
