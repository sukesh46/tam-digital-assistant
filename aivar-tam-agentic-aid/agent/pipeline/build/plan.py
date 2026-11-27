"""Slide plan: code decides forms via choose_form before the model sees a section."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.pipeline.build.fallback import SECTION_PLAN, SectionSpec

ROOT = Path(__file__).resolve().parents[3]
_HELPERS = ROOT / "skills" / "qbr-deck-builder" / "scripts" / "build_helpers.py"


def _choose_form(profile: dict[str, Any], kind: str) -> str:
    """Load choose_form from the skill helpers (single source of truth)."""
    name = "build_helpers_plan"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, _HELPERS)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name].choose_form(profile, kind)


@dataclass(frozen=True)
class PlannedSlide:
    title: str
    form: str  # chart | table | kpi | text
    kind: str


@dataclass(frozen=True)
class SectionPlan:
    key: str
    label: str
    data_keys: tuple[str, ...]
    slides: tuple[PlannedSlide, ...]


def _profile_of(slide_data: dict[str, Any], key: str) -> dict[str, Any]:
    block = slide_data.get(key) or {}
    prof = block.get("profile")
    if isinstance(prof, dict) and prof:
        return prof
    status = str(block.get("status") or "")
    return {"has_data": status == "ok", "row_count": 0, "period_points": 0, "categories_count": 0}


def _slide_kind(section_key: str, slide_title: str) -> str:
    t = slide_title.lower()
    if "monthly" in t or "spend" in t and "service" not in t and "account" not in t:
        return "trend"
    if "by service" in t or "share" in t:
        return "share"
    if "by account" in t or "by category" in t or "by severity" in t:
        return "comparison"
    if "coverage" in t or "heatmap" in t:
        return "grid"
    if "inventory" in t or "cases" in t or "flagged" in t or "database" in t:
        return "lookup"
    if "kpi" in t or "executive summary" in t or "coverage" == t:
        return "target"
    if section_key in {"cover_agenda", "closing", "recommendations"}:
        return "generic"
    if "section:" in t:
        return "generic"
    return "generic"


def _data_key_for_slide(spec: SectionSpec, slide_title: str) -> str | None:
    """Map a slide title to the slide_data key that owns it."""
    low = slide_title.lower()
    mapping = (
        ("commitments", "commitments"),
        ("optimization", "optimization"),
        ("monthly spend", "cost"),
        ("by service", "cost"),
        ("by account", "cost"),
        ("executive", "executive"),
        ("coverage", "coverage"),
        ("support", "support"),
        ("cases", "support"),
        ("inventory", "inventory"),
        ("ec2", "inventory"),
        ("database", "inventory"),
        ("kubernetes", "inventory"),
        ("trusted advisor", "trusted_advisor"),
        ("ta by", "trusted_advisor"),
        ("flagged", "trusted_advisor"),
        ("security", "security"),
    )
    for needle, key in mapping:
        if needle in low and key in spec.data_keys:
            return key
    for key in spec.data_keys:
        if key != "meta":
            return key
    return None


def _form_for(
    slide_data: dict[str, Any],
    spec: SectionSpec,
    slide_title: str,
) -> str:
    # Section dividers / cover / closing are text layouts, not visuals.
    low = slide_title.lower()
    if low.startswith("section:") or low in {"cover", "agenda", "thank you"}:
        return "text"
    if "insufficient" in low:
        return "text"

    key = _data_key_for_slide(spec, slide_title)
    if key is None:
        return "text"
    block = slide_data.get(key) or {}
    if block.get("status") != "ok":
        return "text"

    profile = _profile_of(slide_data, key)
    kind = _slide_kind(spec.key, slide_title)
    return _choose_form(profile, kind)


def build_plan(slide_data: dict[str, Any]) -> list[SectionPlan]:
    """Return the full deck plan with a decided form per slide."""
    out: list[SectionPlan] = []
    for spec in SECTION_PLAN:
        slides = tuple(
            PlannedSlide(
                title=title,
                form=_form_for(slide_data, spec, title),
                kind=_slide_kind(spec.key, title),
            )
            for title in spec.slides
        )
        out.append(
            SectionPlan(
                key=spec.key,
                label=spec.label,
                data_keys=spec.data_keys,
                slides=slides,
            )
        )
    return out


def plan_as_prompt_lines(section: SectionPlan) -> list[str]:
    return [f"{s.title} [{s.form}]" for s in section.slides]
