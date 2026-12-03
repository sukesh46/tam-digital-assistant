"""Phase 6 — only agent/llm may talk to a model (AST/grep boundary)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Patterns that must not appear outside agent/llm/ and tests/.
FORBIDDEN = (
    re.compile(r"bedrock-runtime"),
    re.compile(r"\bconverse\s*\("),
    re.compile(r"\blitellm\b", re.I),
    re.compile(r"\bopenai\b", re.I),
    re.compile(r"\banthropic\b", re.I),
    re.compile(r"chat/completions"),
    re.compile(r"LLM_GATEWAY_BASE_URL"),
    re.compile(r"AI_GATEWAY_BASE_URL"),
)

SKIP_PREFIXES = (
    "agent/llm/",
    "tests/",
    "skills/",
    "docs/",
    ".venv/",
    "frontend/",
    "scripts/secret_scan.py",
)
# Settings *defines* the knobs; deploy preflight lists service endpoints for
# connectivity checks. Neither is a model call site.
SKIP_FILES = frozenset(
    {
        "config/settings.py",
        "deploy/preflight_checks.py",
        # Deprecated re-export shims (Phase 6); names still mention litellm.
        "agent/pipeline/build/model_client.py",
    }
)


def test_model_call_sites_confined_to_agent_llm() -> None:
    offenders: list[str] = []
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if rel in SKIP_FILES or any(rel.startswith(p) for p in SKIP_PREFIXES):
            continue
        if "/__pycache__/" in rel:
            continue
        text = path.read_text(encoding="utf-8")
        for pat in FORBIDDEN:
            if pat.search(text):
                offenders.append(f"{rel}: {pat.pattern}")
    assert offenders == [], "model I/O leaked outside agent/llm:\n" + "\n".join(
        offenders
    )
