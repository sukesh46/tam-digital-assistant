#!/usr/bin/env python3
"""Deterministic DeckSpec → pptx renderer (local + Code Interpreter).

Usage (sandbox or local):
  python render_spec.py deck_spec.json slide_data.json template.pptx out.pptx
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any


def _load_helpers(helpers_path: Path) -> dict[str, Any]:
    import runpy

    return runpy.run_path(str(helpers_path))


def _lookup_path(slide_data: dict[str, Any], data_ref: str) -> Any:
    if not data_ref:
        return None
    parts = [p for p in data_ref.split(".") if p]
    node: Any = slide_data
    for part in parts:
        if not isinstance(node, dict):
            return None
        if part in node:
            node = node[part]
            continue
        # Common nesting: section.data.<key>
        data = node.get("data")
        if isinstance(data, dict) and part in data:
            node = data[part]
            continue
        return None
    return node


def _series_from_ref(slide_data: dict[str, Any], data_ref: str) -> tuple[list, dict]:
    node = _lookup_path(slide_data, data_ref)
    if isinstance(node, dict) and "categories" in node and "series" in node:
        return list(node.get("categories") or ["n/a"]), dict(
            node.get("series") or {"Series": [0.0]}
        )
    # Fallbacks for common cost/support shapes when data_ref is section-only.
    sec_key = (data_ref or "").split(".", 1)[0]
    sec = slide_data.get(sec_key) if sec_key else None
    if isinstance(sec, dict):
        data = sec.get("data") or {}
        for key in ("monthly", "by_service", "by_category", "by_severity"):
            cand = data.get(key) or {}
            if isinstance(cand, dict) and "categories" in cand:
                return list(cand.get("categories") or ["n/a"]), dict(
                    cand.get("series") or {"Series": [0.0]}
                )
    return ["n/a"], {"Series": [0.0]}


def _table_from_ref(slide_data: dict[str, Any], data_ref: str) -> tuple[list, list]:
    node = _lookup_path(slide_data, data_ref)
    if isinstance(node, dict) and "headers" in node:
        return list(node.get("headers") or ["Col"]), list(node.get("rows") or [["—"]])
    sec_key = (data_ref or "").split(".", 1)[0]
    sec = slide_data.get(sec_key) if sec_key else None
    if isinstance(sec, dict):
        data = sec.get("data") or {}
        for key in (
            "by_account",
            "flagged",
            "recent",
            "iam",
            "by_destination",
            "ec2",
            "rows",
        ):
            cand = data.get(key) or {}
            if isinstance(cand, dict) and "headers" in cand:
                return list(cand.get("headers") or ["Col"]), list(
                    cand.get("rows") or [["—"]]
                )
            if key == "rows" and isinstance(cand, list) and cand:
                return ["Item"], [[str(r)] for r in cand[:12]]
    return ["Col"], [["—"]]


def render(
    *,
    spec: dict[str, Any],
    slide_data: dict[str, Any],
    template: Path,
    helpers: Path,
    out_pptx: Path,
) -> int:
    g = _load_helpers(helpers)
    cwd_template = Path("template.pptx")
    if template.resolve() != cwd_template.resolve():
        shutil.copy(template, cwd_template)

    start_deck = g["start_deck"]
    save_deck = g["save_deck"]
    slide_cover = g["slide_cover"]
    slide_agenda = g["slide_agenda"]
    slide_section = g["slide_section"]
    slide_insufficient = g["slide_insufficient"]
    slide_kpi_with_insights = g.get("slide_kpi_with_insights")
    slide_chart_with_insights = g.get("slide_chart_with_insights")
    slide_table = g.get("slide_table")
    slide_closing = g.get("slide_closing")
    new_slide = g["new_slide"]
    set_title = g["set_title"]
    add_bullets = g["add_bullets"]
    prune_empty_placeholders = g["prune_empty_placeholders"]
    check_deck = g["check_deck"]
    slide_count = g["slide_count"]

    start_deck()
    meta = spec.get("meta") or {}
    customer = str(
        meta.get("customer") or (slide_data.get("meta") or {}).get("customer") or "Customer"
    )
    period = str(
        meta.get("period_label")
        or (slide_data.get("meta") or {}).get("period_label")
        or ""
    )
    report_type = str(spec.get("report_type") or "sbr")

    for slide in spec.get("slides") or []:
        stype = str(slide.get("type") or "text")
        title = str(slide.get("title") or "Slide")[:58]
        bullets = [str(b) for b in (slide.get("bullets") or [])][:4]
        footer = str(slide.get("source_footer") or "")
        title_l = title.lower()

        if title_l == "cover" or stype == "cover":
            cover_title = (
                "Quarterly Business Review"
                if report_type == "qbr"
                else "Strategic Business Review"
            )
            slide_cover(cover_title, f"{customer} | {period}")
            continue
        if title_l == "agenda":
            slide_agenda(
                [
                    "Executive Overview",
                    "Financial Analysis",
                    "Operational Analysis",
                    "Trusted Advisor",
                    "Support",
                ]
            )
            continue
        if title_l == "thank you" or stype == "closing":
            if slide_closing:
                slide_closing("Thank you")
            else:
                s = new_slide("Title Only_1")
                set_title(s, "Thank you")
            continue
        if title_l.startswith("section:"):
            slide_section(title.split(":", 1)[-1].strip() or title)
            continue
        if stype == "insufficient":
            slide_insufficient(
                title,
                "coverage",
                bullets[0] if bullets else "Insufficient data",
                "Enable the missing source and re-run.",
            )
            continue
        if stype == "kpi" and slide_kpi_with_insights:
            kpis = [("Metric", "n/a"), ("Status", "ok")]
            slide_kpi_with_insights(
                title, kpis, bullets or ["From collected facts."]
            )
            continue
        if stype in {"chart", "bar", "line"} and slide_chart_with_insights:
            visual = slide.get("visual") or {}
            cats, series = _series_from_ref(
                slide_data, str(visual.get("data_ref") or "")
            )
            kind = "line" if "line" in stype or "monthly" in title_l else "bar"
            slide_chart_with_insights(
                title,
                cats,
                series,
                bullets or ["From collected facts."],
                kind=kind,
            )
            continue
        if stype == "table" and slide_table:
            visual = slide.get("visual") or {}
            headers, rows = _table_from_ref(
                slide_data, str(visual.get("data_ref") or "")
            )
            slide_table(title, headers, rows, note=footer or None)
            continue
        s = new_slide("Title Only_1")
        set_title(s, title)
        if bullets:
            add_bullets(s, bullets, 0.6, 2.0, 12.0, 4.0, size=16)

    prune_empty_placeholders()
    check_deck()
    out_name = out_pptx.name
    save_deck(out_name)
    if Path(out_name).resolve() != out_pptx.resolve():
        shutil.move(out_name, out_pptx)
    return int(slide_count())


def main(argv: list[str] | None = None) -> int:
    argv = list(argv or sys.argv[1:])
    if len(argv) < 4:
        print(
            "usage: render_spec.py deck_spec.json slide_data.json template.pptx out.pptx",
            file=sys.stderr,
        )
        return 2
    spec_path, data_path, template, out = map(Path, argv[:4])
    helpers = Path(__file__).resolve().parent / "build_helpers.py"
    count = render(
        spec=json.loads(spec_path.read_text(encoding="utf-8")),
        slide_data=json.loads(data_path.read_text(encoding="utf-8")),
        template=template,
        helpers=helpers,
        out_pptx=out,
    )
    print(f"SLIDE_COUNT={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
