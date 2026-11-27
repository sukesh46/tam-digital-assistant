"""Phase 6 — build_helpers: choose_form, paged tables, check_deck, native recipes."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPERS = ROOT / "skills" / "qbr-deck-builder" / "scripts" / "build_helpers.py"
TEMPLATE = ROOT / "skills" / "qbr-deck-builder" / "assets" / "template.pptx"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("build_helpers_under_test", HELPERS)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def bh():
    mod = _load_helpers()
    mod.start_deck(str(TEMPLATE))
    yield mod


# ---- choose_form --------------------------------------------------------------
@pytest.mark.parametrize(
    "profile,kind,expected",
    [
        ({"has_data": False}, "trend", "text"),
        ({"has_data": True, "period_points": 2}, "trend", "kpi"),
        ({"has_data": True, "period_points": 3}, "trend", "chart"),
        ({"has_data": True, "categories_count": 4}, "share", "chart"),
        ({"has_data": True, "categories_count": 1}, "share", "kpi"),
        ({"has_data": True, "categories_count": 8}, "comparison", "chart"),
        ({"has_data": True, "categories_count": 9}, "comparison", "table"),
        ({"has_data": True, "row_count": 12}, "lookup", "table"),
        ({"has_data": True, "row_count": 4}, "grid", "table"),
        ({"has_data": True, "row_count": 1}, "target", "kpi"),
        ({"has_data": True, "row_count": 0}, "generic", "text"),
        ({"has_data": True, "row_count": 1}, "generic", "kpi"),
        ({"has_data": True, "row_count": 5, "period_points": 3}, "generic", "chart"),
        ({"has_data": True, "row_count": 12, "period_points": 0}, "generic", "table"),
    ],
)
def test_choose_form_rules(bh, profile, kind, expected) -> None:
    assert bh.choose_form(profile, kind) == expected


# ---- fit / paged tables -------------------------------------------------------
def test_one_row_table_is_single_untitled_page(bh) -> None:
    headers = ["Account", "Region", "Id"]
    rows = [["373949235677", "ap-south-1", "i-1"]]
    slides = bh.slide_table_paged("Compute inventory", headers, rows, source="EC2")
    assert len(slides) == 1
    # Single page keeps the plain title (no "1 of N").
    title = slides[0].shapes.title.text if slides[0].shapes.title else ""
    assert "of" not in title.lower()
    assert "Compute inventory" in title


def test_forty_row_fixture_pages_without_silent_drop(bh) -> None:
    headers = ["Account", "Region", "Instance", "Type", "State"]
    rows = [
        [f"acct-{i:02d}", "ap-south-1", f"i-{i:04d}", "t3.micro", "running"]
        for i in range(40)
    ]
    slides = bh.slide_table_paged(
        "Compute inventory",
        headers,
        rows,
        source="EC2",
        max_pages=10,
    )
    assert len(slides) >= 2
    assert all("of" in (s.shapes.title.text if s.shapes.title else "") for s in slides)

    # Count body rows across pages (header is row 0 of each table).
    total_body = 0
    for s in slides:
        tables = [sh for sh in s.shapes if sh.has_table]
        assert len(tables) == 1
        total_body += tables[0].table.rows.__len__() - 1
    assert total_body == 40

    report = json.loads(bh.check_deck())
    assert report["slides"] == len(slides)
    assert report["issues"] == []


def test_paged_omission_is_announced_when_over_max_pages(bh) -> None:
    headers = ["Col"]
    # Force more pages than max_pages=2
    cap = bh.rows_per_slide()
    rows = [[f"r{i}"] for i in range(cap * 4)]
    slides = bh.slide_table_paged("Long list", headers, rows, max_pages=2)
    assert len(slides) == 2
    # Last page note must mention omitted rows
    texts = []
    for sh in slides[-1].shapes:
        if sh.has_text_frame:
            texts.append(sh.text_frame.text)
    assert any("not shown" in t.lower() or "further rows" in t.lower() for t in texts)
    assert any("omitted" in n.lower() for n in bh._LOG)


def test_shrink_to_fit_truncates_last(bh) -> None:
    long = "X" * 200
    text, size = bh.shrink_to_fit(long, width_in=1.0, size_pt=14, lines=1, floor=10)
    assert text.endswith("…")
    assert size >= 10
    assert len(text) < len(long)


# ---- native recipes + check_deck ---------------------------------------------
def test_native_recipes_and_check_deck_gate(bh) -> None:
    # Keep recipes on separate slides / non-overlapping bands — check_deck now
    # treats partial shape crossings as hard issues.
    s = bh.new_slide("Title Only_1")
    bh.set_title(s, "Spend rose 4%, driven by S3")
    bh.add_line_chart(
        s,
        ["2026-07", "2026-08", "2026-09"],
        {"Total": [10.0, 12.0, 11.5]},
        height=2.8,
    )
    bh.add_kpi_row(s, [("Spend", "$12"), ("MoM", "+4%")], top=bh.CONTENT_TOP + 3.2)
    bh.add_source_footer(s, "Cost Explorer", "2026-07 to 2026-09")

    s2 = bh.new_slide("Title Only_1")
    bh.set_title(s2, "Coverage")
    bh.add_heatmap(
        s2,
        ["cost", "support"],
        ["acct-a", "acct-b"],
        [[3, 1], [0, 2]],
        legend=["none", "partial", "ok", "strong"],
        width=bh.MAIN_W,
    )

    s3 = bh.new_slide("Title Only_1")
    bh.set_title(s3, "SP coverage")
    bh.add_gauge(s3, "SP coverage", 42.0, left=bh.CONTENT_LEFT, size=2.5)

    s4 = bh.new_slide("Title Only_1")
    bh.set_title(s4, "Enrollment")
    bh.add_progress_bar(s4, "Enrolled", 75.0, left=bh.CONTENT_LEFT, top=bh.CONTENT_TOP, width=5.0)
    bh.add_rating_chip(s4, "High", "high", left=bh.CONTENT_LEFT + 5.5, top=bh.CONTENT_TOP)

    s5 = bh.new_slide("Title Only_1")
    bh.set_title(s5, "Milestones")
    bh.add_timeline(
        s5,
        [("2026-07", "Kickoff"), ("2026-09", "Review")],
        top=bh.CONTENT_TOP + 1.0,
    )

    report = json.loads(bh.check_deck())
    assert "issues" in report and "warnings" in report
    assert "visual_ratio" in report
    assert report["slides"] == 5
    assert report["visual_slides"] == 5
    assert report["issues"] == [], report["issues"]


def test_check_deck_visual_ratio_band_documented(bh) -> None:
    """A12: band is 40%–60%; helpers warn outside it for decks with ≥10 slides."""
    # 10 text-only slides => ratio 0 → warning
    for i in range(10):
        s = bh.new_slide("Title Only_1")
        bh.set_title(s, f"Slide {i}")
        bh.add_text(s, "Narrative only", bh.CONTENT_LEFT, bh.CONTENT_TOP, 8, 1)
    report = json.loads(bh.check_deck())
    assert report["visual_ratio"] == 0.0
    assert any("visual ratio" in w.lower() for w in report["warnings"])


# ---- layout zones / overlap gate ---------------------------------------------
def test_kpi_then_insights_reflows_without_overlap(bh) -> None:
    """Full-width KPI followed by Insights must reflow into the main column."""
    s = bh.new_slide("Title Only_1")
    bh.set_title(s, "Executive summary")
    bh.add_kpi_row(
        s,
        [
            ("Total spend", "$0"),
            ("MoM change", "n/a"),
            ("SP/RI coverage", "n/a"),
            ("Accounts", "1"),
            ("Sources", "3/7"),
        ],
        width=bh.CONTENT_W,  # deliberately wrong order / full bleed
    )
    bh.add_insights_box(s, ["Figures come only from collected sources."])

    # Every non-placeholder shape must end left of the rail, except Insights itself.
    rail = bh.Inches(bh.INSIGHTS_LEFT - 0.05)
    insights_ids = set()
    for sh in s.shapes:
        if sh.is_placeholder or sh.left is None:
            continue
        # Insights panel starts at INSIGHTS_LEFT
        if int(sh.left) >= int(bh.Inches(bh.INSIGHTS_LEFT - 0.01)):
            insights_ids.add(sh.shape_id)
            continue
        assert sh.left + sh.width <= rail + bh.Inches(0.02)

    report = json.loads(bh.check_deck())
    assert report["issues"] == [], report["issues"]


def test_insights_then_kpi_uses_main_column(bh) -> None:
    s = bh.new_slide("Title Only_1")
    bh.set_title(s, "Executive summary")
    bh.add_insights_box(s, ["Rail claimed first."])
    bh.add_kpi_row(s, [("Spend", "$12"), ("MoM", "+4%"), ("Accounts", "2")])
    report = json.loads(bh.check_deck())
    assert report["issues"] == [], report["issues"]
    assert bh.main_width() == bh.MAIN_W


def test_slide_kpi_with_insights_recipe(bh) -> None:
    bh.slide_kpi_with_insights(
        "Executive summary",
        [("Total spend", "$10"), ("Accounts", "1")],
        ["Only collected figures."],
    )
    report = json.loads(bh.check_deck())
    assert report["issues"] == [], report["issues"]


def test_check_deck_flags_partial_overlap(bh) -> None:
    """A deliberate partial cross must become an issue (not nested composition)."""
    s = bh.new_slide("Title Only_1")
    bh.set_title(s, "Collision")
    a = s.shapes.add_shape(
        bh.MSO_SHAPE.RECTANGLE,
        bh.Inches(1.0),
        bh.Inches(2.0),
        bh.Inches(4.0),
        bh.Inches(2.0),
    )
    a.fill.solid()
    b = s.shapes.add_shape(
        bh.MSO_SHAPE.RECTANGLE,
        bh.Inches(3.5),
        bh.Inches(2.5),
        bh.Inches(4.0),
        bh.Inches(2.0),
    )
    b.fill.solid()
    report = json.loads(bh.check_deck())
    assert any("overlaps" in issue for issue in report["issues"])
