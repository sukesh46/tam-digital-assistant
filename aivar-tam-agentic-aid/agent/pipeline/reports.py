"""Report-type registry: SBR (today's deck) and QBR (Sample QBR-inspired)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

from agent.pipeline.collectors.registry import SOURCE_KEYS

ReportTypeId = Literal["sbr", "qbr"]

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "skills"

VALID_REPORT_TYPES: frozenset[str] = frozenset({"sbr", "qbr"})
DEFAULT_REPORT_TYPE: ReportTypeId = "sbr"


@dataclass(frozen=True)
class ReportType:
    id: ReportTypeId
    label: str
    collectors: tuple[str, ...]
    template_path: Path
    skill_dir: Path
    shared_dir: Path
    filename_stem: str
    # Plan builder: slide_data → list[SectionPlan] (lazy to avoid import cycles)
    plan_builder_name: str
    slide_catalogue: tuple[dict[str, Any], ...] = ()


# ASSUMPTION: QBR reuses the SBR master template until a dedicated QBR .pptx exists.
_SBR_TEMPLATE = SKILLS / "sbr-deck-builder" / "assets" / "template.pptx"
_QBR_TEMPLATE = _SBR_TEMPLATE  # ASSUMPTION: same master (open question for owner)


def _sbr_plan(slide_data: dict[str, Any]):
    from agent.pipeline.build.plan import build_plan

    return build_plan(slide_data)


def _qbr_section_specs():
    from agent.pipeline.build.fallback import SectionSpec

    return (
        SectionSpec(
            "cover_agenda",
            "Cover and agenda",
            ("Cover", "How to read this deck", "Agenda"),
            ("meta",),
        ),
        SectionSpec(
            "executive",
            "Executive Overview",
            (
                "Section: Executive Overview",
                "Executive KPIs",
                "Urgent findings",
                "Data coverage",
            ),
            ("executive", "coverage", "cost", "optimization", "security"),
        ),
        SectionSpec(
            "financial",
            "Financial Analysis",
            (
                "Section: Financial Analysis",
                "Monthly spend",
                "Spend by service",
                "Spend by account",
                "Commitments",
                "Optimization opportunity",
            ),
            ("cost", "commitments", "optimization"),
        ),
        SectionSpec(
            "operational",
            "Operational posture",
            (
                "Section: Operational posture",
                "EC2 inventory",
                "EC2 posture",
                "RDS and Aurora",
                "ElastiCache",
                "EKS clusters",
            ),
            ("inventory",),
        ),
        SectionSpec(
            "network",
            "Network",
            (
                "Section: Network",
                "Cross-account references",
                "Network findings",
            ),
            ("cross_account", "inventory"),
        ),
        SectionSpec(
            "security_ta",
            "Security and Trusted Advisor",
            (
                "Section: Security and Trusted Advisor",
                "Trusted Advisor",
                "Flagged checks",
                "IAM posture",
            ),
            ("trusted_advisor", "security"),
        ),
        SectionSpec(
            "support",
            "Support",
            (
                "Section: Support",
                "Support by category",
                "Recent cases",
            ),
            ("support",),
        ),
        SectionSpec(
            "recommendations",
            "Recommendations",
            ("Recommendations and next steps",),
            ("executive", "coverage", "optimization"),
        ),
        SectionSpec(
            "appendix",
            "Appendix",
            (
                "Appendix: full inventory",
                "Appendix: optimization",
                "Appendix: support cases",
                "Appendix: cross-account references",
            ),
            ("inventory", "optimization", "support", "cross_account"),
        ),
        SectionSpec(
            "closing",
            "Closing",
            ("Thank you",),
            ("meta",),
        ),
    )


def _qbr_form(form: str, title: str, slide_data: dict[str, Any]) -> str:
    """Posture slides are per-account tables whenever inventory was collected."""
    if title in QBR_TABLE_SLIDES and (slide_data.get("inventory") or {}).get("status") == "ok":
        return "table"
    return form


def _qbr_plan(slide_data: dict[str, Any]):
    from agent.pipeline.build import plan as plan_mod
    from agent.pipeline.build.plan import SectionPlan

    out: list = []
    for spec in _qbr_section_specs():
        slides = tuple(
            plan_mod.PlannedSlide(
                title=title,
                form=_qbr_form(plan_mod._form_for(slide_data, spec, title), title, slide_data),
                kind=plan_mod._slide_kind(spec.key, title),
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


_PLAN_BUILDERS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "sbr": _sbr_plan,
    "qbr": _qbr_plan,
}


_TEXT_TITLES = frozenset({"Cover", "Agenda", "Thank you", "How to read this deck"})
_TABLE_ONLY_MARKERS = (
    "posture", "rds and aurora", "elasticache", "eks clusters", "network findings",
    "inventory", "recent cases", "flagged", "iam", "appendix", "cross-account", "data coverage",
    "spend by account",
)
_CHART_OK_MARKERS = ("monthly spend", "by service", "commitments", "by category", "by severity")
# Overflow tables: appendix slide -> the main slide whose rows they continue.
_APPENDIX_OF = {
    "Appendix: full inventory": "EC2 inventory",
    "Appendix: optimization": "Optimization opportunity",
    "Appendix: support cases": "Recent cases",
    "Appendix: cross-account references": "Cross-account references",
}
# Slides whose content is a per-account table in the QBR (forced when data exists).
QBR_TABLE_SLIDES = frozenset(
    {"EC2 posture", "RDS and Aurora", "ElastiCache", "EKS clusters", "Network findings"}
)


def allowed_visuals_for(title: str) -> list[str]:
    """What the model may choose for a planned slide (``text`` is always safe)."""
    low = title.lower()
    if low.startswith("section:") or title in _TEXT_TITLES:
        return ["text"]
    if "kpi" in low:
        return ["kpi", "text"]
    if any(m in low for m in _CHART_OK_MARKERS):
        return ["chart", "table", "text"]
    if any(m in low for m in _TABLE_ONLY_MARKERS):
        return ["table", "text"]
    return ["chart", "table", "kpi", "text"]


def _slug(title: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:40]


def _entry(section_key: str, data_keys: tuple[str, ...], title: str) -> dict[str, Any]:
    allowed = allowed_visuals_for(title)
    entry: dict[str, Any] = {
        "id": f"{section_key}.{_slug(title)}",
        "section": section_key,
        "title": title,
        "required_sources": list(data_keys),
        "allowed_visuals": allowed,
        # Text-only slides render whatever the data status; data slides need ok sources.
        "min_status": "any" if allowed == ["text"] else "ok",
    }
    if title in _APPENDIX_OF:
        entry["appendix_of"] = _APPENDIX_OF[title]
    return entry


def _sbr_catalogue() -> tuple[dict[str, Any], ...]:
    from agent.pipeline.build.fallback import SECTION_PLAN

    return tuple(_entry(s.key, s.data_keys, title) for s in SECTION_PLAN for title in s.slides)


def _qbr_catalogue() -> tuple[dict[str, Any], ...]:
    return tuple(
        _entry(s.key, s.data_keys, title) for s in _qbr_section_specs() for title in s.slides
    )


REPORT_TYPES: dict[str, ReportType] = {
    "sbr": ReportType(
        id="sbr",
        label="Strategic Business Review",
        collectors=tuple(SOURCE_KEYS),
        template_path=_SBR_TEMPLATE,
        skill_dir=SKILLS / "sbr-deck-builder",
        shared_dir=SKILLS / "_shared",
        filename_stem="SBR",
        plan_builder_name="sbr",
    ),
    "qbr": ReportType(
        id="qbr",
        label="Quarterly Business Review",
        collectors=tuple(SOURCE_KEYS),
        template_path=_QBR_TEMPLATE,
        skill_dir=SKILLS / "qbr-deck-builder",
        shared_dir=SKILLS / "_shared",
        filename_stem="QBR",
        plan_builder_name="qbr",
    ),
}


def normalize_report_type(value: str | None) -> ReportTypeId:
    """Default sbr. Reject unknown values (caller maps to invalid_report_type)."""
    if value is None or str(value).strip() == "":
        return DEFAULT_REPORT_TYPE
    raw = str(value).strip().lower()
    if raw not in VALID_REPORT_TYPES:
        raise ValueError(raw)
    return raw  # type: ignore[return-value]


def get_report(report_type: str | None) -> ReportType:
    return REPORT_TYPES[normalize_report_type(report_type)]


def build_plan_for(report_type: str | None, slide_data: dict[str, Any]):
    report = get_report(report_type)
    return _PLAN_BUILDERS[report.plan_builder_name](slide_data)


def deck_filename(report_type: str | None, customer: str, period_label: str) -> str:
    import re

    stem = get_report(report_type).filename_stem
    slug = re.sub(r"[^A-Za-z0-9]+", "_", customer).strip("_")[:40] or "customer"
    period = re.sub(r"[^A-Za-z0-9]+", "_", period_label).strip("_")[:30] or "period"
    return f"{stem}_{slug}_{period}.pptx"


def skill_reference_paths(report: ReportType) -> list[Path]:
    """Paths a skill's SKILL.md may reference; used by the existence test."""
    shared = report.shared_dir / "references"
    local = report.skill_dir / "references"
    return [
        report.skill_dir / "SKILL.md",
        report.shared_dir / "scripts" / "build_helpers.py",
        report.template_path,
        shared / "data-contract.md",
        shared / "insufficient-data.md",
        shared / "design-tokens.md",
        shared / "facts-and-insights.md",
        local / "deck-structure.md",
        local / "python-pptx-rules.md",
        local / "visual-selection.md",
        local / "layouts.md",
    ]


def slide_catalogue_for(report_type: str | None) -> tuple[dict[str, Any], ...]:
    rid = normalize_report_type(report_type)
    if rid == "qbr":
        return _qbr_catalogue()
    return _sbr_catalogue()
