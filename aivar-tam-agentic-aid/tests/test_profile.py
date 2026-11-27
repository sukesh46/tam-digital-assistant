"""Phase 3 — data profile (TDD)."""

from __future__ import annotations

from agent.pipeline.normalise.profile import Profile, build_profile, ROWS_PER_SLIDE


def test_profile_no_data() -> None:
    p = build_profile(has_data=False, rows=[], series={}, categories=[])
    assert p.has_data is False
    assert p.row_count == 0
    assert p.pages_needed == 0


def test_profile_pages_and_truncation() -> None:
    rows = [[f"r{i}"] for i in range(40)]
    p = build_profile(
        has_data=True,
        rows=rows,
        series={"A": [1.0, 2.0, 3.0]},
        categories=["2026-07", "2026-08", "2026-09"],
        max_rows_kept=24,
    )
    assert p.row_count == 40
    assert p.pages_needed == (40 + ROWS_PER_SLIDE - 1) // ROWS_PER_SLIDE
    assert p.truncated_count == 16
    assert p.series_count == 1
    assert p.categories_count == 3
    assert p.period_points == 3
    assert isinstance(p, Profile)
