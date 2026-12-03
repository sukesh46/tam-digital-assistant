"""Phase 1 (v2) — settings is the single source of config (TDD)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_ENV_KEYS = (
    "AWS_REGION",
    "MODEL_ID",
    "MODEL_REGION",
    "MODEL_PROVIDER",
    "LITELLM_BASE_URL",
    "LITELLM_MODEL",
    "LITELLM_API_KEY",
    "LITELLM_SECRET_ARN",
    "SKILL_MODE",
    "CODE_PROTOCOL",
    "EXECUTION_MODE",
    "STACK_PREFIX",
    "READONLY_ROLE_NAME",
    "RUNTIME_ROLE_NAME",
    "MAX_ACCOUNTS",
    "MAX_ACCOUNTS_PER_JOB",
    "MICROVM_CAP",
    "ACCOUNTS_PER_MICROVM",
    "THREAD_POOL_WORKERS",
    "COLLECT_GLOBAL_WORKERS",
    "COLLECT_PER_ACCOUNT_CONCURRENCY",
    "COLLECT_SERVICE_CE_CONCURRENCY",
    "COLLECT_SERVICE_SUPPORT_CONCURRENCY",
    "PER_ACCOUNT_REGION_CAP",
    "COLLECT_DEADLINE_SECONDS",
    "COLLECT_SFN_TASK_TIMEOUT_SECONDS",
    "COLLECT_SFN_TASK_ATTEMPTS",
    "COLLECT_MAX_PAGES",
    "IAM_REPORT_DEADLINE_SECONDS",
    "XREF_POLICY_SAMPLE_CAP",
    "MAX_MONTHS",
    "DEFAULT_TAM_ID",
    "OWNER_TAG",
    "EXTERNAL_ID_PARAM_PREFIX",
    "EXTERNAL_ID_PARAM",
    "JOBS_TABLE",
    "OUTPUT_BUCKET",
    "PORTFOLIOS_TABLE",
    "REGISTRY_TABLE",
    "CROSS_ACCOUNT_MODE",
    "CUSTOMERS_TABLE",
    "CE_REGION",
    "COH_REGION",
    "SUPPORT_REGION",
    "TRUSTED_ADVISOR_REGION",
    "AGENT_RUNTIME_ARN",
    "COLLECT_STATE_MACHINE_ARN",
    "DECK_PREFER_FALLBACK",
    "AI_GATEWAY_BASE_URL",
    "AI_GATEWAY_API_KEY",
)


def _reload_settings(monkeypatch: pytest.MonkeyPatch, **env: str):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import config.settings as settings_mod

    importlib.reload(settings_mod)
    return settings_mod.load_settings()


def test_v2_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _reload_settings(monkeypatch)
    assert s.AWS_REGION == "ap-south-1"
    # VERIFY (live): bare amazon.nova-micro-v1:0 rejects on-demand in ap-south-1.
    # Keep the working APAC inference profile as the default; MODEL_ID still switches alone.
    assert s.MODEL_ID == "apac.amazon.nova-micro-v1:0"
    assert s.MODEL_REGION == "ap-south-1"
    assert s.SKILL_MODE == "inline"
    assert s.CODE_PROTOCOL == "tool"
    assert s.EXECUTION_MODE == "threads"
    assert s.STACK_PREFIX == "aivar-tam-aid"
    assert s.READONLY_ROLE_NAME == "AivarTAM-ReadOnly-Review"
    assert s.RUNTIME_ROLE_NAME == "aivar-tam-aid-runtime-role"
    assert s.MAX_ACCOUNTS_PER_JOB == 60
    assert s.MAX_ACCOUNTS == 60  # deprecated alias
    assert s.MICROVM_CAP == 20
    assert s.ACCOUNTS_PER_MICROVM == 1
    assert s.THREAD_POOL_WORKERS == 6
    assert s.COLLECT_GLOBAL_WORKERS == 6
    assert s.COLLECT_PER_ACCOUNT_CONCURRENCY == 4
    assert s.PER_ACCOUNT_REGION_CAP == 4
    assert s.COLLECT_DEADLINE_SECONDS == 600
    assert s.COLLECT_MAX_PAGES == 100
    assert s.IAM_REPORT_DEADLINE_SECONDS == 60
    assert s.XREF_POLICY_SAMPLE_CAP == 0
    assert s.MAX_MONTHS == 12
    assert s.DEFAULT_TAM_ID == "tam-test-001"
    assert s.OWNER_TAG == "Sukesh"
    assert s.EXTERNAL_ID_PARAM_PREFIX == "/aivar-tam-aid/external-id"
    assert s.CE_REGION == "us-east-1"
    assert s.SUPPORT_REGION == "us-east-1"
    assert s.TRUSTED_ADVISOR_REGION == "us-east-1"
    assert s.AGENT_RUNTIME_ARN == ""
    assert s.CUSTOMERS_TABLE == ""
    assert s.DECK_PREFER_FALLBACK == "1"
    assert s.MODEL_PROVIDER == "bedrock"
    assert s.LITELLM_BASE_URL == ""
    assert s.LITELLM_MODEL == ""
    assert s.LITELLM_API_KEY == ""
    assert s.LITELLM_SECRET_ARN == ""
    assert s.AI_GATEWAY_BASE_URL == "https://PLACEHOLDER-ai-gateway.example"
    assert s.AI_GATEWAY_API_KEY == "PLACEHOLDER_AI_GATEWAY_KEY"
    assert s.display_model_id == s.MODEL_ID


def test_env_overrides_model_and_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _reload_settings(
        monkeypatch,
        MODEL_ID="global.anthropic.claude-sonnet-4-6",
        EXECUTION_MODE="microvm",
        MAX_ACCOUNTS="10",
    )
    assert s.MODEL_ID == "global.anthropic.claude-sonnet-4-6"
    assert s.EXECUTION_MODE == "microvm"
    assert s.MAX_ACCOUNTS == 10


def test_litellm_provider_and_display_model(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _reload_settings(
        monkeypatch,
        MODEL_PROVIDER="litellm",
        MODEL_ID="us.anthropic.claude-sonnet-5-5",
        LITELLM_BASE_URL="https://litellm.example/",
        LITELLM_MODEL="claude-sonnet-5-5",
        LITELLM_SECRET_ARN="arn:aws:secretsmanager:us-east-1:123456789012:secret:x",
    )
    assert s.MODEL_PROVIDER == "litellm"
    assert s.LITELLM_BASE_URL == "https://litellm.example"
    assert s.display_model_id == "claude-sonnet-5-5"


def test_skill_mode_code_protocol_execution_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, SKILL_MODE="nope")
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, CODE_PROTOCOL="nope")
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, EXECUTION_MODE="nope")
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, MODEL_PROVIDER="openai")


def test_positive_int_settings_reject_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, MAX_ACCOUNTS="0")
    with pytest.raises(ValueError):
        _reload_settings(monkeypatch, THREAD_POOL_WORKERS="-1")


def test_no_other_module_reads_os_environ_directly() -> None:
    """Guardrail: only config/settings.py may call os.environ / getenv for app config."""
    offenders: list[str] = []
    skip_prefixes = (
        "tests/",
        "skills/",
        "docs/",
        "scripts/secret_scan.py",
        ".venv/",
        "venv/",
    )
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "config/settings.py":
            continue
        if any(rel.startswith(p) for p in skip_prefixes):
            continue
        if "/__pycache__/" in rel or "/site-packages/" in rel or rel.endswith(".pyc"):
            continue
        text = path.read_text(encoding="utf-8")
        if "os.environ" in text or "os.getenv(" in text:
            offenders.append(rel)
    assert offenders == []


def test_env_example_documents_v2_knobs() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in (
        "EXECUTION_MODE",
        "READONLY_ROLE_NAME",
        "RUNTIME_ROLE_NAME",
        "MAX_ACCOUNTS",
        "MAX_ACCOUNTS_PER_JOB",
        "MICROVM_CAP",
        "ACCOUNTS_PER_MICROVM",
        "THREAD_POOL_WORKERS",
        "COLLECT_GLOBAL_WORKERS",
        "COLLECT_PER_ACCOUNT_CONCURRENCY",
        "PER_ACCOUNT_REGION_CAP",
        "COLLECT_DEADLINE_SECONDS",
        "COLLECT_MAX_PAGES",
        "IAM_REPORT_DEADLINE_SECONDS",
        "XREF_POLICY_SAMPLE_CAP",
        "MAX_MONTHS",
        "DEFAULT_TAM_ID",
        "EXTERNAL_ID_PARAM_PREFIX",
        "MODEL_PROVIDER",
        "LITELLM_BASE_URL",
        "LITELLM_MODEL",
        "LITELLM_SECRET_ARN",
        "AI_GATEWAY_BASE_URL",
        "AI_GATEWAY_API_KEY",
        "CROSS_ACCOUNT_MODE",
        "DECK_AUTHORING_MODE",
        "LLM_GATEWAY_BASE_URL",
    ):
        assert key in text, key
    assert "AWS_ACCESS_KEY_ID" not in text
    assert "AKIA" not in text


def test_gitignore_keeps_secrets_and_template_exception() -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in text
    assert "*.pem" in text
    assert "node_modules/" in text
    assert "!skills/sbr-deck-builder/assets/template.pptx" in text


def test_v2_skill_bundle_present() -> None:
    sbr = ROOT / "skills" / "sbr-deck-builder"
    qbr = ROOT / "skills" / "qbr-deck-builder"
    shared = ROOT / "skills" / "_shared"
    assert (sbr / "SKILL.md").is_file()
    assert (qbr / "SKILL.md").is_file()
    assert (shared / "scripts" / "build_helpers.py").is_file()
    assert (shared / "references" / "facts-and-insights.md").is_file()
    assert (sbr / "references" / "visual-selection.md").is_file()
    assert (qbr / "references" / "visual-selection.md").is_file()
    helpers = (shared / "scripts" / "build_helpers.py").read_text(encoding="utf-8")
    assert "def choose_form(" in helpers
    assert "def slide_table_paged(" in helpers
    # Skill script paths are thin shims to _shared
    assert (sbr / "scripts" / "build_helpers.py").is_file()
    assert (qbr / "scripts" / "build_helpers.py").is_file()
