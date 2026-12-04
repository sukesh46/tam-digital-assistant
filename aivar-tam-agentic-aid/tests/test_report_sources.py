"""Collection follows the report type (SBR skips cross-account); API zip is self-contained."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent.pipeline.execution import build_tasks
from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.normalise.collation import merge_envelopes_in_memory
from agent.pipeline.reports import REPORT_TYPES
from config.report_catalog import (
    PAYER_KEYS,
    SOURCE_KEYS,
    excluded_sources_for,
    normalize_report_type,
    source_totals_for,
    sources_for,
)

ROOT = Path(__file__).resolve().parents[1]
A, B = "111122223333", "444455556666"


def test_sbr_skips_cross_account_and_qbr_collects_everything() -> None:
    assert "cross_account" not in sources_for("sbr")
    assert set(sources_for("sbr")) == set(SOURCE_KEYS) - {"cross_account"}
    assert sources_for("qbr") == tuple(SOURCE_KEYS)
    assert excluded_sources_for("sbr") == ("cross_account",)
    assert excluded_sources_for("qbr") == ()
    assert sources_for(None) == sources_for("sbr")  # default report is the SBR
    with pytest.raises(ValueError):
        normalize_report_type("monthly")


def test_report_registry_uses_the_catalog() -> None:
    for rid, report in REPORT_TYPES.items():
        assert report.collectors == sources_for(rid)


def test_source_totals_per_mode() -> None:
    mode2 = source_totals_for("qbr", member_count=3, has_management=False)
    assert set(mode2) == set(SOURCE_KEYS) and set(mode2.values()) == {3}
    mode1 = source_totals_for("sbr", member_count=3, has_management=True)
    assert "cross_account" not in mode1
    assert all(mode1[k] == 1 for k in PAYER_KEYS)
    assert mode1["support"] == 3


def test_member_tasks_skip_excluded_and_payer_sources_without_duplicates() -> None:
    sbr = build_tasks(member_ids=[A], management_id=None, excluded_sources=("cross_account",))
    assert sbr[0].skip_sources == ("cross_account",)
    both = build_tasks(member_ids=[A, B], management_id="999900001111", excluded_sources=("cross_account",))
    member = next(t for t in both if t.kind == "collect_account")
    assert set(member.skip_sources) == set(PAYER_KEYS) | {"cross_account"}
    assert len(member.skip_sources) == len(set(member.skip_sources))
    qbr = build_tasks(member_ids=[A], management_id=None)
    assert qbr[0].skip_sources == ()


def _member(aid: str) -> dict:
    return {
        "kind": "collect_account",
        "account_id": aid,
        "sources": {k: {"status": "ok", "data": {}, "reason": ""} for k in SOURCE_KEYS},
    }


def test_merge_leaves_excluded_sources_out_entirely() -> None:
    members = [_member(A), _member(B)]
    raw = merge_envelopes_in_memory(members=members, payer=None, sources=sources_for("sbr"))
    assert "cross_account" not in raw and set(raw) == set(sources_for("sbr"))
    everything = merge_envelopes_in_memory(members=members, payer=None)
    assert set(everything) == set(SOURCE_KEYS)  # default unchanged


def test_slide_data_counts_only_collected_sources() -> None:
    kw = dict(customer_name="c", account_ids=[A], period_start="2026-01-01", period_end="2026-03-31")
    sbr = build_slide_data({}, sources=sources_for("sbr"), **kw)
    rows = [r["source"] for r in sbr["coverage"]["data"]["rows"]]
    assert "cross_account" not in rows and len(rows) == 7
    assert sbr["executive"]["data"]["sources_total"] == 7
    assert any("of 7 sources" in f["text"] for f in sbr["coverage"]["facts"])
    assert sbr["cross_account"]["status"] == "insufficient"  # schema placeholder only
    qbr = build_slide_data({}, **kw)
    assert len(qbr["coverage"]["data"]["rows"]) == 8
    assert qbr["executive"]["data"]["sources_total"] == 8


def test_excluded_source_is_not_reported_as_insufficient_or_sent_to_the_model() -> None:
    from agent.llm.digest import build_digest
    from agent.pipeline.build.deck_agent import _insufficient_sections

    slide = build_slide_data(
        {}, customer_name="c", account_ids=[A], period_start="2026-01-01",
        period_end="2026-03-31", sources=sources_for("sbr"),
    )
    slide["meta"]["excluded_sources"] = ["cross_account"]
    assert "cross_account" not in _insufficient_sections(slide)
    assert "cross_account" in _insufficient_sections({**slide, "meta": {}})
    assert "cross_account" not in build_digest(slide, max_chars=50000)["sections"]


def test_job_row_carries_totals_and_exclusions(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.api import jobs

    items: list[dict] = []

    class _T:
        def put_item(self, Item):  # noqa: N803
            items.append(Item)

    monkeypatch.setattr(jobs, "_table", lambda: _T())
    jobs.create_job(
        tam_id="t", customer_name="c", account_ids=[A, B],
        period={"start": "2026-01-01", "end": "2026-03-31"}, report_type="sbr",
    )
    item = items[0]
    assert item["sources_excluded"] == ["cross_account"]
    assert item["source_totals"]["support"] == 2 and "cross_account" not in item["source_totals"]
    assert item["source_progress"] == {k: {} for k in item["source_totals"]}


def test_api_lambda_package_imports_without_the_agent_package(tmp_path: Path) -> None:
    """The deploy zip holds only backend/ and config/; the API must import from those."""
    stage = tmp_path / "pkg"
    stage.mkdir()
    for name in ("backend", "config"):
        shutil.copytree(ROOT / name, stage / name, ignore=shutil.ignore_patterns("__pycache__"))
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import backend.api.handler;"
        "bad=[m for m in sys.modules if m=='agent' or m.startswith('agent.')];"
        "print('LEAK' if bad else 'OK')"
    )
    out = subprocess.run(
        [sys.executable, "-I", "-c", code, str(stage)],
        capture_output=True, text=True, cwd=tmp_path,
    )
    assert out.returncode == 0, out.stderr[-600:]
    assert out.stdout.strip() == "OK"
