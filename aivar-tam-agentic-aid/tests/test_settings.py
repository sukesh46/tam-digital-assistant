"""Phase 1 — settings is the single source of config (TDD)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _reload_settings(monkeypatch: pytest.MonkeyPatch, **env: str):
    for key in (
        "AWS_REGION",
        "MODEL_ID",
        "MODEL_REGION",
        "SKILL_MODE",
        "CODE_PROTOCOL",
        "STACK_PREFIX",
        "READONLY_ROLE_NAME",
        "DEFAULT_TAM_ID",
        "OWNER_TAG",
        "EXTERNAL_ID_PARAM",
        "JOBS_TABLE",
        "OUTPUT_BUCKET",
        "PORTFOLIOS_TABLE",
        "CE_REGION",
        "COH_REGION",
        "SUPPORT_REGION",
        "TRUSTED_ADVISOR_REGION",
        "AGENT_RUNTIME_ARN",
        "DECK_PREFER_FALLBACK",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import config.settings as settings_mod

    importlib.reload(settings_mod)
    return settings_mod.load_settings()


def test_defaults_use_apac_nova_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _reload_settings(monkeypatch)
    assert s.AWS_REGION == "ap-south-1"
    assert s.MODEL_ID == "apac.amazon.nova-micro-v1:0"
    assert s.MODEL_REGION == "ap-south-1"
    assert s.SKILL_MODE == "inline"
    assert s.CODE_PROTOCOL == "tool"
    assert s.STACK_PREFIX == "aivar-tam-aid"
    assert s.READONLY_ROLE_NAME == "aivar-tam-aid-readonly"
    assert s.DEFAULT_TAM_ID == "tam-sukesh"
    assert s.OWNER_TAG == "Sukesh"
    assert s.EXTERNAL_ID_PARAM is None
    assert s.CE_REGION == "us-east-1"
    assert s.SUPPORT_REGION == "us-east-1"
    assert s.AGENT_RUNTIME_ARN == ""
    assert s.DECK_PREFER_FALLBACK == "1"


def test_env_overrides_model_id(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _reload_settings(monkeypatch, MODEL_ID="global.anthropic.claude-sonnet-4-6")
    assert s.MODEL_ID == "global.anthropic.claude-sonnet-4-6"


def test_skill_mode_and_code_protocol_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, SKILL_MODE="nope")
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, CODE_PROTOCOL="nope")


def test_no_other_module_reads_os_environ_directly() -> None:
    """Guardrail: only config/settings.py may call os.environ / getenv for app config."""
    offenders: list[str] = []
    skip_prefixes = (
        "tests/",
        "skills/",
        "docs/",
        "scripts/secret_scan.py",
    )
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "config/settings.py":
            continue
        if any(rel.startswith(p) for p in skip_prefixes):
            continue
        text = path.read_text(encoding="utf-8")
        if "os.environ" in text or "os.getenv(" in text:
            offenders.append(rel)
    assert offenders == []
