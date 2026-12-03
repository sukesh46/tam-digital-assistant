#!/usr/bin/env python3
"""Deterministic DeckSpec → pptx renderer (local + Code Interpreter).

Usage (sandbox or local):
  python render_spec.py deck_spec.json slide_data.json template.pptx out.pptx
"""

from __future__ import annotations

import json
import re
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


_PLACEHOLDER_RE = re.compile(r"\{\{\s*fact\s*:\s*([A-Za-z0-9_.\-]+)\s*\}\}", re.I)

# Used only when the spec gives no data_ref (first match wins).
_DEFAULT_REFS: tuple[tuple[str, str], ...] = (
    ("ec2 posture", "inventory.ec2_posture"),
    ("rds and aurora", "inventory.rds"),
    ("elasticache", "inventory.cache"),
    ("eks clusters", "inventory.eks"),
    ("network findings", "inventory.network"),
    ("monthly spend", "cost.monthly"),
    ("by service", "cost.by_service"),
    ("by account", "cost.by_account"),
    ("commitments", "commitments"),
    ("support by category", "support.by_category"),
    ("by severity", "support.by_severity_month"),
    ("recent cases", "support.recent"),
    ("trusted advisor", "trusted_advisor.by_category"),
    ("flagged", "trusted_advisor.flagged"),
    ("ec2", "inventory.ec2"),
    ("rds", "inventory.data_k8s"),
    ("elasticache", "inventory.data_k8s"),
    ("eks", "inventory.data_k8s"),
    ("iam", "security.iam"),
    ("optimization", "optimization.top"),
    ("cross-account", "cross_account.by_destination"),
)

_SECTION_HINTS: tuple[tuple[str, str], ...] = (
    ("network findings", "inventory"),
    ("cross-account", "cross_account"),
    ("network", "cross_account"),
    ("support", "support"),
    ("trusted", "trusted_advisor"),
    ("flagged", "trusted_advisor"),
    ("iam", "security"),
    ("security", "security"),
    ("commitment", "commitments"),
    ("optimization", "optimization"),
    ("ec2", "inventory"),
    ("rds", "inventory"),
    ("elasticache", "inventory"),
    ("eks", "inventory"),
    ("inventory", "inventory"),
    ("spend", "cost"),
    ("cost", "cost"),
    ("coverage", "coverage"),
    ("executive", "executive"),
)


def _facts_by_id(slide_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for block in slide_data.values():
        if isinstance(block, dict):
            for fact in block.get("facts") or []:
                if isinstance(fact, dict) and fact.get("id"):
                    out.setdefault(str(fact["id"]), fact)
    return out


def _subst(text: str, facts: dict[str, dict[str, Any]], limit: int = 140) -> str:
    """Replace {{fact:id}} with the fact's own text; unknown ids never leak braces."""

    def repl(m: re.Match[str]) -> str:
        fact = facts.get(m.group(1))
        return str(fact.get("text")) if fact else "—"

    out = " ".join(_PLACEHOLDER_RE.sub(repl, str(text)).split())
    return out if len(out) <= limit else out[: limit - 1].rstrip() + "…"


def _section_for(slide: dict[str, Any], slide_data: dict[str, Any]) -> str | None:
    visual = slide.get("visual") or {}
    root = str(visual.get("data_ref") or "").split(".", 1)[0]
    if root and isinstance(slide_data.get(root), dict):
        return root
    prefix = str(slide.get("id") or "").split(".", 1)[0]
    if prefix and isinstance(slide_data.get(prefix), dict):
        return prefix
    title = str(slide.get("title") or "").lower()
    for needle, key in _SECTION_HINTS:
        if needle in title and isinstance(slide_data.get(key), dict):
            return key
    return None


def _ref_for(slide: dict[str, Any]) -> str:
    visual = slide.get("visual") or {}
    ref = str(visual.get("data_ref") or "")
    if ref:
        return ref
    title = str(slide.get("title") or "").lower()
    for needle, default in _DEFAULT_REFS:
        if needle in title:
            return default
    return ""


def _is_series(node: Any) -> bool:
    return isinstance(node, dict) and "categories" in node and "series" in node


def _series_from_ref(slide_data: dict[str, Any], data_ref: str) -> tuple[list, dict]:
    node = _lookup_path(slide_data, data_ref)
    if _is_series(node):
        return list(node.get("categories") or ["n/a"]), dict(node.get("series") or {"Series": [0.0]})
    # A section reference: its data may itself be a series (e.g. commitments) ...
    if isinstance(node, dict) and _is_series(node.get("data")):
        data = node["data"]
        return list(data.get("categories") or ["n/a"]), dict(data.get("series") or {"Series": [0.0]})
    # ... or hold the common named series.
    sec_key = (data_ref or "").split(".", 1)[0]
    sec = slide_data.get(sec_key) if sec_key else None
    if isinstance(sec, dict):
        data = sec.get("data") or {}
        for key in ("monthly", "by_service", "by_category", "by_severity_month"):
            cand = data.get(key) or {}
            if _is_series(cand) and cand.get("categories"):
                return list(cand["categories"]), dict(cand.get("series") or {"Series": [0.0]})
    return ["n/a"], {"Series": [0.0]}


def _table_from_ref(slide_data: dict[str, Any], data_ref: str) -> tuple[list, list] | None:
    """The referenced table, or None when that data was not collected."""
    node = _lookup_path(slide_data, data_ref)
    if isinstance(node, dict) and "headers" in node:
        return list(node.get("headers") or ["Col"]), list(node.get("rows") or [["—"]])
    # A section-only reference: first table-shaped value (stable dict order). A
    # reference to a specific table that does not exist must NOT fall through to a
    # different table, or the slide would show unrelated data.
    if "." not in (data_ref or ""):
        sec = slide_data.get(data_ref) if data_ref else None
        if isinstance(sec, dict):
            for cand in (sec.get("data") or {}).values():
                if isinstance(cand, dict) and "headers" in cand:
                    return list(cand.get("headers") or ["Col"]), list(cand.get("rows") or [["—"]])
    return None


def _fmt_fact_value(fact: dict[str, Any]) -> str:
    raw = fact.get("value")
    unit = str(fact.get("unit") or "")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return str(raw) if raw not in (None, "") else "—"
    if unit == "USD":
        if abs(val) >= 1_000_000:
            return f"${val / 1_000_000:.1f}M"
        if abs(val) >= 1_000:
            return f"${val / 1_000:.1f}K"
        return f"${val:,.0f}"
    if unit == "%":
        return f"{val:.1f}%"
    if unit == "count":
        return f"{int(val):,}"
    return f"{val:g}"


def _kpis_for(section: str | None, slide_data: dict[str, Any], limit: int = 4) -> list[tuple[str, str]]:
    block = slide_data.get(section) if section else None
    items: list[tuple[str, str]] = []
    if isinstance(block, dict):
        for fact in block.get("facts") or []:
            if isinstance(fact, dict) and fact.get("value") not in (None, ""):
                label = str(fact.get("id") or "").split(".")[-1].replace("_", " ").capitalize()
                items.append((label, _fmt_fact_value(fact)))
            if len(items) >= limit:
                break
        if not items:
            items.append(("Status", str(block.get("status") or "n/a").capitalize()))
    return items or [("Status", "n/a")]


def render(
    *,
    spec: dict[str, Any],
    slide_data: dict[str, Any],
    template: Path,
    helpers: Path,
    out_pptx: Path,
) -> int:
    """Render in a scratch directory: the helpers expect ./template.pptx, and we
    must not leave copies of it (or partial decks) in the caller's directory."""
    import os
    import tempfile

    template, helpers, out_pptx = template.resolve(), helpers.resolve(), out_pptx.resolve()
    previous = os.getcwd()
    work = tempfile.mkdtemp(prefix="render_spec_")
    try:
        os.chdir(work)
        return _render_in_cwd(
            spec=spec, slide_data=slide_data, template=template, helpers=helpers, out_pptx=out_pptx
        )
    finally:
        os.chdir(previous)
        shutil.rmtree(work, ignore_errors=True)


def _render_in_cwd(
    *,
    spec: dict[str, Any],
    slide_data: dict[str, Any],
    template: Path,
    helpers: Path,
    out_pptx: Path,
) -> int:
    g = _load_helpers(helpers)
    shutil.copy(template, Path("template.pptx"))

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
    facts = _facts_by_id(slide_data)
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
    slides = list(spec.get("slides") or [])
    chapters = [
        str(s.get("title") or "").split(":", 1)[-1].strip()
        for s in slides
        if str(s.get("title") or "").lower().startswith("section:")
    ]

    for slide in slides:
        stype = str(slide.get("type") or "text")
        title = _subst(str(slide.get("title") or "Slide"), facts, limit=58)
        bullets = [_subst(b, facts) for b in (slide.get("bullets") or [])][:4]
        footer = str(slide.get("source_footer") or "")
        notes = [
            str(facts[f]["text"]) for f in (slide.get("notes_fact_ids") or []) if f in facts
        ] or None
        title_l = title.lower()
        section = _section_for(slide, slide_data)

        if title_l == "cover" or stype == "cover":
            cover_title = (
                "Quarterly Business Review"
                if report_type == "qbr"
                else "Strategic Business Review"
            )
            slide_cover(cover_title, f"{customer} | {period}")
            continue
        if title_l == "agenda":
            slide_agenda(chapters or ["Overview"])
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
            block = slide_data.get(section) if section else None
            block = block if isinstance(block, dict) else {}
            slide_insufficient(
                title,
                section or "coverage",
                str(block.get("reason") or (bullets[0] if bullets else "Insufficient data")),
                str(block.get("how_to_enable") or "Enable the missing source and re-run."),
            )
            continue
        if stype == "kpi" and slide_kpi_with_insights:
            slide_kpi_with_insights(
                title,
                _kpis_for(section, slide_data),
                bullets or ["From collected facts."],
                source=footer,
                period=period,
                notes=notes,
            )
            continue
        if stype in {"chart", "bar", "line"} and slide_chart_with_insights:
            cats, series = _series_from_ref(slide_data, _ref_for(slide))
            visual = slide.get("visual") or {}
            kind = str(visual.get("kind") or "")
            kind = kind if kind in {"bar", "line"} else (
                "line" if "monthly" in title_l or "commitments" in title_l else "bar"
            )
            slide_chart_with_insights(
                title,
                cats,
                series,
                bullets or ["From collected facts."],
                kind=kind,
                source=footer,
                period=period,
                notes=notes,
            )
            continue
        if stype == "table" and slide_table:
            table = _table_from_ref(slide_data, _ref_for(slide))
            if table is None:
                # Never print an empty table: say what is missing and how to get it.
                block = slide_data.get(section) if section else None
                reason = (
                    (block or {}).get("reason")
                    if isinstance(block, dict) and (block or {}).get("reason")
                    else "This view was not collected for the selected accounts."
                )
                slide_insufficient(
                    title,
                    section or "coverage",
                    str(reason),
                    "Check that the read-only role includes the newer read actions, then re-run.",
                )
                continue
            headers, rows = table
            slide_table(
                title, headers, rows, note=bullets[0] if bullets else "",
                source=footer, period=period, notes=notes,
            )
            continue
        s = new_slide("Title Only_1")
        set_title(s, title)
        if bullets:
            add_bullets(s, bullets, 0.6, 2.0, 12.0, 4.0, size=16)

    prune_empty_placeholders()
    check_deck()
    out_name = out_pptx.name
    save_deck(out_name)
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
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
