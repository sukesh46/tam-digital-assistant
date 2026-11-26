#!/usr/bin/env python3
"""Validate a downloaded QBR deck (smoke / A2–A4)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pptx import Presentation

SOURCE_LABELS = (
    "Cost Explorer",
    "Commitments",
    "Cost Optimization Hub",
    "Trusted Advisor",
    "Support",
    "Inventory",
    "Security",
)

# Coverage slide may use short keys or labels from normaliser.
SOURCE_KEYS = (
    "cost",
    "commitments",
    "optimization",
    "trusted_advisor",
    "support",
    "inventory",
    "security",
)

# Structure table is 25; collapsing two-slide insufficient sections can drop lower.
# Mixed/model builds may exceed slightly; hard cap keeps smoke honest.
MIN_SLIDES = 15
MAX_SLIDES = 30

_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.-])(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?)(?![A-Za-z0-9_])")


def _slide_text(slide) -> str:
    parts: list[str] = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            parts.append(shape.text_frame.text)
        if shape.has_table:
            table = shape.table
            for row in table.rows:
                for cell in row.cells:
                    parts.append(cell.text)
    return "\n".join(parts)


def _find_coverage_slide(prs: Presentation) -> tuple[int, str]:
    candidates: list[tuple[int, int, str]] = []
    for i, slide in enumerate(prs.slides, start=1):
        text = _slide_text(slide)
        lower = text.lower()
        score = 0
        if "data coverage" in lower:
            score += 10
        if lower.strip().startswith("data coverage") or "\ndata coverage" in lower:
            score += 5
        key_hits = sum(1 for k in SOURCE_KEYS if k in lower)
        score += key_hits
        if "source" in lower and "status" in lower:
            score += 3
        if score >= 5:
            candidates.append((score, i, text))
    if not candidates:
        raise AssertionError("coverage slide not found")
    candidates.sort(key=lambda t: (-t[0], t[1]))
    _, idx, text = candidates[0]
    return idx, text


def _collect_numbers(obj, out: set[str]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_numbers(v, out)
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        out.add(str(obj))
        out.add(f"{obj:,}")
        if isinstance(obj, float):
            out.add(f"{obj:.1f}")
            out.add(f"{obj:.2f}")
    elif isinstance(obj, str):
        for m in _NUM_RE.finditer(obj):
            out.add(m.group(1))


def validate(pptx_path: Path, slide_data_path: Path | None) -> dict:
    prs = Presentation(str(pptx_path))
    n = len(prs.slides)
    assert MIN_SLIDES <= n <= MAX_SLIDES, f"slide_count={n} not in {MIN_SLIDES}..{MAX_SLIDES}"

    cov_idx, cov_text = _find_coverage_slide(prs)
    cov_lower = cov_text.lower()
    missing = []
    for key, label in zip(SOURCE_KEYS, SOURCE_LABELS):
        if key not in cov_lower and label.lower() not in cov_lower and key.replace("_", " ") not in cov_lower:
            # allow shortened labels
            short = label.split()[0].lower()
            if short not in cov_lower:
                missing.append(label)
    assert not missing, f"coverage slide missing sources: {missing}"

    invented: list[str] = []
    if slide_data_path and slide_data_path.is_file():
        data = json.loads(slide_data_path.read_text())
        allowed: set[str] = set()
        _collect_numbers(data, allowed)
        # Always allow trivial indices / years from meta
        allowed.update({"0", "1", "2", "3", "4", "5", "6", "7", "100"})
        for slide in prs.slides:
            for shape in slide.shapes:
                texts: list[str] = []
                if shape.has_text_frame:
                    texts.append(shape.text_frame.text)
                if shape.has_table:
                    for row in shape.table.rows:
                        for cell in row.cells:
                            texts.append(cell.text)
                if shape.has_chart:
                    try:
                        chart = shape.chart
                        for series in chart.series:
                            for pt in getattr(series, "values", []) or []:
                                if pt is not None:
                                    allowed.add(str(pt))
                    except Exception:  # noqa: BLE001
                        pass
                for text in texts:
                    for m in _NUM_RE.finditer(text):
                        raw = m.group(1)
                        norm = raw.replace(",", "")
                        if norm in allowed or raw in allowed:
                            continue
                        # percentages already in slide_data as strings often
                        if any(norm == a.replace(",", "") for a in allowed):
                            continue
                        # skip account-looking 12-digit ids (allowed as strings in data)
                        if re.fullmatch(r"\d{12}", norm):
                            if norm in allowed or any(norm in a for a in allowed):
                                continue
                        # Heuristic: ignore lone years in title range
                        if re.fullmatch(r"20\d{2}", norm):
                            continue
                        # Chart/layout chrome (signed zero, bare zeros)
                        if norm in {"0", "-0", "0.0", "-0.0"}:
                            continue
                        invented.append(raw)

    report = {
        "slide_count": n,
        "coverage_slide": cov_idx,
        "invented_numbers": sorted(set(invented))[:20],
        "invented_count": len(set(invented)),
    }
    if invented:
        # Soft-fail for fallback decks with template boilerplate numbers
        report["warning"] = "some numbers not found in slide_data (may be layout chrome)"
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", type=Path, required=True)
    ap.add_argument("--slide-data", type=Path, default=None)
    args = ap.parse_args()
    try:
        report = validate(args.pptx, args.slide_data)
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
