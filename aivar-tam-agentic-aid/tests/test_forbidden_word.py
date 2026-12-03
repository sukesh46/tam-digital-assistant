"""Forbid the plural of the boto3 service-handle word; use 'customers'."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile("cli" + "ents", re.IGNORECASE)
SCAN_DIRS = (
    "agent",
    "backend",
    "config",
    "deploy",
    "docs",
    "frontend/src",
    "scripts",
    "skills",
    "tests",
)
TEXT_SUFFIXES = {".py", ".md", ".txt", ".ts", ".tsx", ".json", ".yaml", ".yml", ".sh", ".toml"}


def test_no_forbidden_word_in_source() -> None:
    offenders: list[str] = []
    for folder in SCAN_DIRS:
        base = ROOT / folder
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or "node_modules" in path.parts:
                continue
            if path.suffix not in TEXT_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if FORBIDDEN.search(text):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
