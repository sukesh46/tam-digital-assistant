"""Shim: helpers live in skills/_shared/scripts/build_helpers.py (Phase 5)."""
from __future__ import annotations

import runpy
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2] / "_shared" / "scripts" / "build_helpers.py"
_globals = runpy.run_path(str(_SHARED))
globals().update({k: v for k, v in _globals.items() if not str(k).startswith("_")})
