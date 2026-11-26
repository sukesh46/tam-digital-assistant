"""Phase 1 — secret scan must fail closed on credential-like strings (TDD)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ROOT / "scripts" / "secret_scan.py"

# Built at runtime so this source file itself does not trip the scanner.
_EXAMPLE_AKIA = "AKIA" + "IOSFODNN7EXAMPLE"


def _run(cwd: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCAN), *extra],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_secret_scan_script_exists() -> None:
    assert SCAN.is_file()


def test_clean_tree_passes(tmp_path: Path) -> None:
    (tmp_path / "ok.txt").write_text("hello customers\nMODEL_ID=apac.amazon.nova-micro-v1:0\n")
    (tmp_path / ".env.example").write_text("AWS_REGION=ap-south-1\n")
    result = _run(tmp_path, "--root", str(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr


def test_fails_on_access_key_id_assignment(tmp_path: Path) -> None:
    (tmp_path / "leak.env").write_text(f"AWS_ACCESS_KEY_ID={_EXAMPLE_AKIA}\n")
    result = _run(tmp_path, "--root", str(tmp_path))
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "AWS_ACCESS_KEY_ID" in combined or "AKIA" in combined


def test_fails_on_akia_pattern(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_text(f'KEY = "{_EXAMPLE_AKIA}"\n')
    result = _run(tmp_path, "--root", str(tmp_path))
    assert result.returncode != 0


def test_skips_env_example_placeholders(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(
        "# export AWS_PROFILE=default\nAWS_REGION=ap-south-1\n"
    )
    result = _run(tmp_path, "--root", str(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr


def test_repo_root_scan_passes() -> None:
    result = _run(ROOT, "--root", str(ROOT))
    assert result.returncode == 0, result.stdout + result.stderr
