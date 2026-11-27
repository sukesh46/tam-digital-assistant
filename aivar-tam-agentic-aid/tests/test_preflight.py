"""Phase 2 — preflight helpers (TDD; no live AWS in unit tests)."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from deploy import preflight_checks as pc

ROOT = Path(__file__).resolve().parents[1]


def test_required_tools_list_covers_deploy_prereqs() -> None:
    names = {t[0] for t in pc.REQUIRED_TOOLS}
    assert {"aws", "docker", "node", "npm", "python3", "jq", "zip"}.issubset(names)


def test_account_confirmation_accepts_exact_match() -> None:
    assert pc.confirm_account_id("123456789012", "123456789012") is True
    assert pc.confirm_account_id("123456789012", " 123456789012 ") is True


def test_account_confirmation_rejects_mismatch() -> None:
    assert pc.confirm_account_id("123456789012", "999999999999") is False
    assert pc.confirm_account_id("123456789012", "") is False


def test_chunk_roundtrip_helpers() -> None:
    raw = b"hello-pptx-bytes" * 1000
    chunks = pc.chunk_b64(raw, size=64)
    assert len(chunks) > 1
    assert pc.join_b64(chunks) == raw


def test_template_path_resolves() -> None:
    path = pc.template_pptx_path(ROOT)
    assert path.is_file()
    assert path.stat().st_size > 1000


def test_preflight_shell_exists_and_is_executable() -> None:
    script = ROOT / "deploy" / "preflight.sh"
    assert script.is_file()
    assert script.stat().st_mode & 0o111


def test_secret_scan_invoked_by_preflight_script() -> None:
    text = (ROOT / "deploy" / "preflight.sh").read_text(encoding="utf-8")
    assert "secret_scan.py" in text
    assert "preflight_checks.py" in text


def test_system_interpreter_id_and_pptx_check_in_source() -> None:
    """v2 VERIFY: system interpreter + import pptx must be exercised in preflight."""
    assert pc.SYSTEM_INTERPRETER_ID == "aws.codeinterpreter.v1"
    src = Path(pc.__file__).read_text(encoding="utf-8")
    assert "import pptx" in src
    assert "sessionTimeoutSeconds" in src
    assert "writeFiles" in src
    assert "executeCode" in src


def test_base_stack_script_deploys_00_base() -> None:
    """deploy.sh / phase scripts must target infra/00-base.yaml."""
    deploy = (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8")
    assert "00-base.yaml" in deploy
