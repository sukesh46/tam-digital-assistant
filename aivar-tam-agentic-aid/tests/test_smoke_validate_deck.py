"""Unit checks for smoke deck validator."""

from __future__ import annotations

from pathlib import Path

import pytest

from deploy.smoke_validate_deck import validate

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "pptx",
    [
        ROOT / "out/phase5/qbr_fallback.pptx",
        ROOT / "out/phase5/qbr_mixed.pptx",
    ],
)
def test_validate_existing_pptx(pptx: Path) -> None:
    if not pptx.is_file():
        pytest.skip(f"missing fixture {pptx}")
    report = validate(pptx, None)
    assert 15 <= report["slide_count"] <= 30
    assert report["coverage_slide"] >= 1


def test_deploy_scripts_exist() -> None:
    for name in ("deploy.sh", "smoke_test.sh", "teardown.sh", "deploy_frontend.sh"):
        path = ROOT / "deploy" / name
        assert path.is_file(), name
        text = path.read_text()
        assert text.startswith("#!/")
