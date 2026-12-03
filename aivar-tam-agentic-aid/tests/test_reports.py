"""Phase 5 — report registry, validation, filenames, skill refs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.reports import (
    DEFAULT_REPORT_TYPE,
    REPORT_TYPES,
    build_plan_for,
    deck_filename,
    get_report,
    normalize_report_type,
    skill_reference_paths,
)
from agent.pipeline.build.fallback import fallback_snippet
from backend.api.portfolio import CustomerRef
from backend.api.validate import ValidationError, validate_job_payload

ROOT = Path(__file__).resolve().parents[1]


def _customers() -> list[CustomerRef]:
    return [
        CustomerRef(
            customer_id="cust-1",
            customer_name="Acme",
            management_id="999988887777",
            member_account_ids=["111122223333"],
        )
    ]


def test_default_report_type_is_sbr() -> None:
    assert DEFAULT_REPORT_TYPE == "sbr"
    assert normalize_report_type(None) == "sbr"
    assert normalize_report_type("") == "sbr"


def test_invalid_report_type_raises() -> None:
    with pytest.raises(ValueError):
        normalize_report_type("weekly")


def test_validate_job_payload_report_type_default_and_reject() -> None:
    out = validate_job_payload(
        customer_id="cust-1",
        management_id=None,
        member_account_ids=["111122223333"],
        period_start="2026-07",
        period_end="2026-09",
        customer_name="Acme",
        customers=_customers(),
    )
    assert out["report_type"] == "sbr"

    out_q = validate_job_payload(
        customer_id="cust-1",
        management_id=None,
        member_account_ids=["111122223333"],
        period_start="2026-07",
        period_end="2026-09",
        customer_name="Acme",
        customers=_customers(),
        report_type="qbr",
    )
    assert out_q["report_type"] == "qbr"

    with pytest.raises(ValidationError) as exc:
        validate_job_payload(
            customer_id="cust-1",
            management_id=None,
            member_account_ids=["111122223333"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=_customers(),
            report_type="annual",
        )
    assert exc.value.code == "invalid_report_type"


def test_deck_filename_stems() -> None:
    assert deck_filename("sbr", "Acme Corp", "2026-07 to 2026-09").startswith("SBR_")
    assert deck_filename("qbr", "Acme Corp", "2026-07 to 2026-09").startswith("QBR_")
    assert deck_filename(None, "Acme", "Q3").startswith("SBR_")


def test_skill_reference_paths_exist_for_both_reports() -> None:
    for rid in ("sbr", "qbr"):
        report = get_report(rid)
        missing = [p for p in skill_reference_paths(report) if not p.exists()]
        assert missing == [], f"{rid} missing {missing}"


def test_qbr_plan_renders_under_fixtures() -> None:
    raw = json.loads(
        (ROOT / "agent/pipeline/normalise/fixtures/raw_all_ok.json").read_text(
            encoding="utf-8"
        )
    )
    slide = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-10-01",
    )
    slide["meta"]["report_type"] = "qbr"
    plan = build_plan_for("qbr", slide)
    keys = [s.key for s in plan]
    assert keys[0] == "cover_agenda"
    assert "network" in keys
    assert "appendix" in keys
    assert keys[-1] == "closing"
    # Fallback snippets must exist for every QBR section (prefer_fallback path).
    for section in plan:
        code = fallback_snippet(section.key, slide, report_type="qbr")
        assert code.strip()
        assert "slide_" in code or "new_slide" in code


def test_report_types_share_helpers() -> None:
    sbr = REPORT_TYPES["sbr"]
    qbr = REPORT_TYPES["qbr"]
    assert sbr.shared_dir == qbr.shared_dir
    assert (sbr.shared_dir / "scripts" / "build_helpers.py").is_file()
    # ASSUMPTION: QBR reuses SBR template master
    assert qbr.template_path == sbr.template_path
    from agent.pipeline.reports import slide_catalogue_for

    assert len(slide_catalogue_for("sbr")) >= 20
    assert len(slide_catalogue_for("qbr")) >= 20
