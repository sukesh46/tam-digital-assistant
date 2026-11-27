"""Data profile: shape of a section for choose_form / model prompts (v2 §13.4)."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

ROWS_PER_SLIDE = 12


@dataclass
class Profile:
    has_data: bool
    row_count: int
    pages_needed: int
    truncated_count: int
    series_count: int
    categories_count: int
    max_label_len: int
    period_points: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_profile(
    *,
    has_data: bool,
    rows: list[Any] | None = None,
    series: dict[str, list[Any]] | None = None,
    categories: list[Any] | None = None,
    max_rows_kept: int | None = None,
    max_label_len: int | None = None,
) -> Profile:
    rows = rows or []
    series = series or {}
    categories = categories or []
    row_count = len(rows)
    if not has_data:
        return Profile(
            has_data=False,
            row_count=0,
            pages_needed=0,
            truncated_count=0,
            series_count=0,
            categories_count=0,
            max_label_len=0,
            period_points=0,
        )
    pages = math.ceil(row_count / ROWS_PER_SLIDE) if row_count else 0
    truncated = 0
    if max_rows_kept is not None and row_count > max_rows_kept:
        truncated = row_count - max_rows_kept
    # period_points: length of first series, else category count when time-like
    period_points = 0
    if series:
        first = next(iter(series.values()))
        period_points = len(first)
    elif categories:
        period_points = len(categories)
    labels = []
    for row in rows:
        if isinstance(row, (list, tuple)) and row:
            labels.append(str(row[0]))
        elif isinstance(row, str):
            labels.append(row)
    for key in series:
        labels.append(str(key))
    computed_max = max((len(x) for x in labels), default=0)
    return Profile(
        has_data=True,
        row_count=row_count,
        pages_needed=pages,
        truncated_count=truncated,
        series_count=len(series),
        categories_count=len(categories) if categories else len(series),
        max_label_len=max_label_len if max_label_len is not None else computed_max,
        period_points=period_points,
    )
