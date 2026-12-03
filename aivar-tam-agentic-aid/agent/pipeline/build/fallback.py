"""Deterministic section recipes when the model fails (C7 safety net)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from agent.pipeline.normalise.facts import Fact, guard_insight_list


@dataclass(frozen=True)
class SectionSpec:
    key: str
    label: str
    slides: tuple[str, ...]
    data_keys: tuple[str, ...]


SECTION_PLAN: tuple[SectionSpec, ...] = (
    SectionSpec(
        "cover_agenda",
        "Cover and agenda",
        ("Cover", "Agenda"),
        ("meta",),
    ),
    SectionSpec(
        "executive",
        "Executive Overview",
        ("Section: Executive Overview", "Executive KPIs", "Data coverage"),
        ("executive", "coverage"),
    ),
    SectionSpec(
        "engagements",
        "Engagements and Utilization",
        ("Section: Engagements", "Support by category"),
        ("support",),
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
            "Optimization",
        ),
        ("cost", "commitments", "optimization"),
    ),
    SectionSpec(
        "operational",
        "Operational Analysis",
        ("Section: Operational Analysis", "EC2 inventory", "Databases and Kubernetes"),
        ("inventory",),
    ),
    SectionSpec(
        "trusted_advisor",
        "Trusted Advisor Analysis",
        ("Section: Trusted Advisor", "TA by category", "Flagged checks", "Security posture"),
        ("trusted_advisor", "security"),
    ),
    SectionSpec(
        "support_detail",
        "Support Analysis",
        ("Section: Support Analysis", "Cases by severity", "Recent cases"),
        ("support",),
    ),
    SectionSpec(
        "recommendations",
        "Recommendations",
        ("Recommendations and next steps",),
        ("executive", "coverage"),
    ),
    SectionSpec(
        "closing",
        "Closing",
        ("Thank you",),
        ("meta",),
    ),
)


def _status(slide_data: dict[str, Any], key: str) -> str:
    return str((slide_data.get(key) or {}).get("status") or "error")


def _facts_from_section(section: dict[str, Any]) -> list[Fact]:
    out: list[Fact] = []
    for raw in section.get("facts") or []:
        if not isinstance(raw, dict):
            continue
        try:
            value = raw.get("value")
            out.append(
                Fact(
                    id=str(raw.get("id") or ""),
                    text=str(raw.get("text") or ""),
                    value=None if value in (None, "") else Decimal(str(value)),
                    unit=str(raw.get("unit") or ""),
                    direction=raw.get("direction") or "none",  # type: ignore[arg-type]
                    source=str(raw.get("source") or ""),
                    severity=raw.get("severity") or "info",  # type: ignore[arg-type]
                    accounts=tuple(raw.get("accounts") or ()),
                )
            )
        except Exception:  # noqa: BLE001
            continue
    return out


def expected_slides_for(section_key: str, slide_data: dict[str, Any]) -> int:
    """Approximate slide count after deck-structure collapse rules."""
    if section_key == "cover_agenda":
        # SBR: Cover+Agenda; QBR: Cover+How to read+Agenda
        return 3 if (slide_data.get("meta") or {}).get("report_type") == "qbr" else 2
    if section_key == "executive":
        return 4 if (slide_data.get("meta") or {}).get("report_type") == "qbr" else 3
    if section_key == "engagements":
        return 1 if _status(slide_data, "support") != "ok" else 2
    if section_key == "financial":
        n = 1  # section
        n += 3 if _status(slide_data, "cost") == "ok" else 1
        # commitments+optimization: one insuff slide if both bad, else each
        c_ok = _status(slide_data, "commitments") == "ok"
        o_ok = _status(slide_data, "optimization") == "ok"
        if c_ok and o_ok:
            n += 2
        elif c_ok or o_ok:
            n += 2
        else:
            n += 1
        return n
    if section_key == "operational":
        if (slide_data.get("meta") or {}).get("report_type") == "qbr":
            return 1 if _status(slide_data, "inventory") != "ok" else 6
        return 1 if _status(slide_data, "inventory") != "ok" else 3
    if section_key == "network":
        return 1 if _status(slide_data, "cross_account") != "ok" else 3
    if section_key in {"trusted_advisor", "security_ta"}:
        n = 1
        ta = _status(slide_data, "trusted_advisor")
        n += 1 if ta != "ok" else 2
        n += 1 if _status(slide_data, "security") == "ok" else 1
        return n
    if section_key in {"support_detail", "support"}:
        return 1 if _status(slide_data, "support") != "ok" else 3
    if section_key == "appendix":
        return 4
    if section_key == "recommendations":
        return 1
    if section_key == "closing":
        return 1
    return 1


def _insuff(title: str, source: str, section: dict[str, Any]) -> str:
    reason = json.dumps(section.get("reason") or "Insufficient data")
    how = json.dumps(section.get("how_to_enable") or "")
    return f"slide_insufficient({json.dumps(title)}, {json.dumps(source)}, {reason}, {how})\n"


def fallback_snippet(
    section_key: str,
    slide_data: dict[str, Any],
    *,
    report_type: str | None = None,
) -> str:
    """Return a python snippet (no import) that builds one section group."""
    meta = slide_data.get("meta") or {}
    customer = meta.get("customer") or "Customer"
    period = meta.get("period_label") or ""
    report = (report_type or meta.get("report_type") or "sbr").lower()
    lines: list[str] = []

    if section_key == "cover_agenda":
        title = (
            "Quarterly Business Review"
            if report == "qbr"
            else "Strategic Business Review"
        )
        lines.append(
            f"slide_cover({title!r}, {json.dumps(customer + ' | ' + period)})"
        )
        if report == "qbr":
            lines.append(
                "s = new_slide('Title Only_1'); set_title(s, 'How to read this deck')"
            )
            lines.append(
                "add_bullets(s, ["
                "'Numbers come only from collected facts.',"
                "'Insufficient slides mean a source was unavailable.',"
                "'Use the word customers; never invent figures.'"
                "], 0.6, 2.0, 12.0, 4.0, size=16)"
            )
            lines.append(
                "slide_agenda(['Executive Overview','Financial Analysis',"
                "'Operational posture','Network','Security and Trusted Advisor',"
                "'Support','Appendix'])"
            )
        else:
            lines.append(
                "slide_agenda(['Executive Overview','Engagements and Utilization',"
                "'Financial Analysis','Operational Analysis','Trusted Advisor Analysis',"
                "'Support Analysis'])"
            )
        return "\n".join(lines) + "\n"

    if section_key == "executive":
        lines.append("slide_section('Executive Overview')")
        exe = slide_data.get("executive") or {}
        if exe.get("status") == "ok":
            data = exe.get("data") or {}
            spend = data.get("total_spend_usd")
            mom = data.get("mom_change_pct")
            sp = data.get("sp_ri_coverage_pct")
            kpis = [
                ("Total spend", "n/a" if spend is None else f"${float(spend):,.0f}"),
                ("MoM change", "n/a" if mom is None else f"{float(mom):.1f}%"),
                ("SP/RI coverage", "n/a" if sp is None else f"{float(sp):.1f}%"),
                (
                    "Accounts",
                    str(data.get("accounts_covered") or "n/a"),
                ),
                (
                    "Sources",
                    f"{data.get('sources_ok', 0)}/{data.get('sources_total', 7)}",
                ),
            ]
            insights = guard_insight_list(
                [
                    "Figures come only from collected sources.",
                    "Unavailable sources are listed on the coverage slide.",
                ],
                _facts_from_section(exe),
            )
            lines.append(
                f"slide_kpi_with_insights('Executive summary', {kpis!r}, {insights!r})"
            )
        else:
            lines.append(_insuff("Executive summary", "executive", exe))
        cov = slide_data.get("coverage") or {}
        if cov.get("status") == "ok":
            rows = [
                [r.get("source"), r.get("scope"), r.get("status"), r.get("note")]
                for r in (cov.get("data") or {}).get("rows") or []
            ]
            lines.append(
                f"slide_table('Data coverage', ['Source','Scope','Status','Note'], {rows!r},"
                " note='Per-source collection status')"
            )
        else:
            lines.append(_insuff("Data coverage", "coverage", cov))
        if report == "qbr":
            lines.append(
                "s = new_slide('Title Only_1'); set_title(s, 'Urgent findings')"
            )
            lines.append(
                "add_bullets(s, ["
                "'Ranked from collected facts only; no invented urgency.',"
                "'Enable missing sources on the coverage slide to deepen this list.'"
                "], 0.6, 2.0, 12.0, 4.0, size=16)"
            )
        return "\n".join(lines) + "\n"

    if section_key == "engagements":
        lines.append("slide_section('Engagements and Utilization')")
        support = slide_data.get("support") or {}
        if support.get("status") == "ok":
            bc = (support.get("data") or {}).get("by_category") or {}
            lines.append(
                "slide_chart_with_insights('Support cases by category',"
                f" {bc.get('categories')!r}, {bc.get('series')!r},"
                " ['Case counts from the Support API.'], kind='bar')"
            )
        else:
            lines.append(_insuff("Support engagement summary", "support", support))
        return "\n".join(lines) + "\n"

    if section_key == "financial":
        lines.append("slide_section('Financial Analysis')")
        cost = slide_data.get("cost") or {}
        if cost.get("status") == "ok":
            data = cost.get("data") or {}
            monthly = data.get("monthly") or {}
            by_svc = data.get("by_service") or {}
            by_acct = data.get("by_account") or {}
            lines.append(
                "slide_chart_with_insights('Monthly spend',"
                f" {monthly.get('categories')!r}, {monthly.get('series')!r},"
                " ['Amortized cost from Cost Explorer.'], kind='line')"
            )
            lines.append(
                "slide_chart_with_insights('Spend by service',"
                f" {by_svc.get('categories')!r}, {by_svc.get('series')!r},"
                " ['Top services plus Other.'], stacked=True)"
            )
            lines.append(
                "slide_table('Spend by account',"
                f" {by_acct.get('headers')!r}, {by_acct.get('rows')!r},"
                " note='Source: Cost Explorer')"
            )
        else:
            lines.append(_insuff("Cost Explorer", "cost", cost))
        commitments = slide_data.get("commitments") or {}
        optimization = slide_data.get("optimization") or {}
        if commitments.get("status") == "ok":
            d = commitments.get("data") or {}
            lines.append(
                "slide_chart_with_insights('Savings Plans and RI',"
                f" {d.get('categories')!r}, {d.get('series')!r},"
                " ['Coverage and utilization.'], kind='line')"
            )
        if optimization.get("status") == "ok":
            top = (optimization.get("data") or {}).get("top") or {}
            lines.append(
                "slide_table('Cost optimization recommendations',"
                f" {top.get('headers')!r}, {top.get('rows')!r},"
                " note='Cost Optimization Hub')"
            )
        if commitments.get("status") != "ok" and optimization.get("status") != "ok":
            lines.append(
                _insuff(
                    "Commitments and optimization",
                    "commitments",
                    commitments if commitments.get("reason") else optimization,
                )
            )
        elif commitments.get("status") != "ok":
            lines.append(_insuff("Savings Plans and RI", "commitments", commitments))
        elif optimization.get("status") != "ok":
            lines.append(
                _insuff("Cost optimization recommendations", "optimization", optimization)
            )
        return "\n".join(lines) + "\n"

    if section_key == "operational" and report != "qbr":
        lines.append("slide_section('Operational Analysis')")
        inv = slide_data.get("inventory") or {}
        if inv.get("status") == "ok":
            data = inv.get("data") or {}
            ec2 = data.get("ec2") or {}
            dk = data.get("data_k8s") or {}
            lines.append(
                f"slide_table('Compute inventory', {ec2.get('headers')!r}, {ec2.get('rows')!r},"
                " note='EC2')"
            )
            lines.append(
                f"slide_table('Databases and Kubernetes', {dk.get('headers')!r}, {dk.get('rows')!r},"
                " note='RDS / EKS / ElastiCache')"
            )
        else:
            lines.append(_insuff("Inventory", "inventory", inv))
        return "\n".join(lines) + "\n"

    if section_key == "trusted_advisor":
        lines.append("slide_section('Trusted Advisor Analysis')")
        ta = slide_data.get("trusted_advisor") or {}
        if ta.get("status") == "ok":
            data = ta.get("data") or {}
            bc = data.get("by_category") or {}
            flagged = data.get("flagged") or {}
            lines.append(
                "slide_chart_with_insights('Trusted Advisor by category',"
                f" {bc.get('categories')!r}, {bc.get('series')!r},"
                " ['Check counts by category.'], stacked=True)"
            )
            lines.append(
                f"slide_table('Flagged checks', {flagged.get('headers')!r}, {flagged.get('rows')!r})"
            )
        else:
            lines.append(_insuff("Trusted Advisor", "trusted_advisor", ta))
        sec = slide_data.get("security") or {}
        if sec.get("status") == "ok":
            iam = (sec.get("data") or {}).get("iam") or {}
            lines.append(
                f"slide_table('Security posture (IAM)', {iam.get('headers')!r}, {iam.get('rows')!r})"
            )
        else:
            lines.append(_insuff("Security posture", "security", sec))
        return "\n".join(lines) + "\n"

    if section_key == "support_detail":
        lines.append("slide_section('Support Analysis')")
        support = slide_data.get("support") or {}
        if support.get("status") == "ok":
            data = support.get("data") or {}
            sev = data.get("by_severity_month") or {"categories": [], "series": {}}
            recent = data.get("recent") or {}
            if sev.get("categories"):
                lines.append(
                    "slide_chart_with_insights('Cases by severity and month',"
                    f" {sev.get('categories')!r}, {sev.get('series')!r},"
                    " ['Support case trend.'], stacked=True)"
                )
            else:
                lines.append(
                    _insuff("Cases by severity and month", "support", support)
                )
            lines.append(
                f"slide_table('Recent cases', {recent.get('headers')!r}, {recent.get('rows')!r})"
            )
        else:
            lines.append(_insuff("Support Analysis", "support", support))
        return "\n".join(lines) + "\n"

    if section_key == "recommendations":
        cov = slide_data.get("coverage") or {}
        rows = (cov.get("data") or {}).get("rows") or []
        missing = [r.get("source") for r in rows if r.get("status") != "ok"]
        bullets = []
        if missing:
            bullets.append(
                "Most sources were not enabled; enable them to get a full review: "
                + ", ".join(str(m) for m in missing)
            )
        else:
            bullets.append("All primary sources returned data for this review period.")
        bullets.append("Re-run after enabling Cost Optimization Hub and a paid Support plan.")
        bullets.append("Confirm inventory across all active regions for customers' accounts.")
        lines.append("s = new_slide('Title Only_1'); set_title(s, 'Recommendations and next steps')")
        lines.append(f"add_bullets(s, {bullets!r}, 0.6, 2.0, 12.0, 4.0, size=16)")
        return "\n".join(lines) + "\n"

    if section_key == "closing":
        lines.append("slide_closing('Thank you')")
        return "\n".join(lines) + "\n"

    # ---- QBR-only section keys (Tier A+B) ---------------------------------
    if section_key == "network":
        lines.append("slide_section('Network')")
        xa = slide_data.get("cross_account") or {}
        if xa.get("status") == "ok":
            by_dest = (xa.get("data") or {}).get("by_destination") or {}
            lines.append(
                f"slide_table('Cross-account references', {by_dest.get('headers')!r}, "
                f"{by_dest.get('rows')!r}, note='Grouped by destination; evidence in S3')"
            )
            lines.append(
                "s = new_slide('Title Only_1'); set_title(s, 'Network findings')"
            )
            lines.append(
                "add_bullets(s, ["
                "'Peerings, TGW, security-group pairs and RAM shares were scanned.',"
                "'Raw evidence stays in S3; the table above is the summary.'"
                "], 0.6, 2.0, 12.0, 4.0, size=16)"
            )
        else:
            lines.append(_insuff("Cross-account references", "cross_account", xa))
        return "\n".join(lines) + "\n"

    if section_key == "security_ta":
        # Same recipes as trusted_advisor SBR section.
        return fallback_snippet("trusted_advisor", slide_data, report_type=report)

    if section_key == "support":
        return fallback_snippet("support_detail", slide_data, report_type=report)

    if section_key == "appendix":
        lines.append("slide_section('Appendix')")
        for title, source in (
            ("Appendix: full inventory", "inventory"),
            ("Appendix: optimization", "optimization"),
            ("Appendix: support cases", "support"),
            ("Appendix: cross-account references", "cross_account"),
        ):
            sec = slide_data.get(source) or {}
            if sec.get("status") == "ok":
                lines.append(
                    "s = new_slide('Title Only_1'); "
                    f"set_title(s, {title!r})"
                )
                lines.append(
                    "add_bullets(s, ["
                    "'Full rows are in slide_data; presentation tables are capped.',"
                    "'See the main section for the top rows shown in the meeting.'"
                    "], 0.6, 2.0, 12.0, 4.0, size=14)"
                )
            else:
                lines.append(_insuff(title, source, sec))
        return "\n".join(lines) + "\n"

    if section_key == "operational" and report == "qbr":
        lines.append("slide_section('Operational posture')")
        inv = slide_data.get("inventory") or {}
        if inv.get("status") == "ok":
            data = inv.get("data") or {}
            ec2 = data.get("ec2") or {}
            dk = data.get("data_k8s") or {}
            lines.append(
                f"slide_table('EC2 inventory', {ec2.get('headers')!r}, {ec2.get('rows')!r},"
                " note='EC2')"
            )
            lines.append(
                f"slide_table('RDS and Aurora', {dk.get('headers')!r}, {dk.get('rows')!r},"
                " note='RDS / EKS / ElastiCache')"
            )
            lines.append(
                "s = new_slide('Title Only_1'); set_title(s, 'EC2 posture')"
            )
            lines.append(
                "add_bullets(s, ["
                "'Graviton, IMDSv2 and public-IP posture need Tier B field collectors.',"
                "'Inventory tables above remain the source of truth for counts.'"
                "], 0.6, 2.0, 12.0, 4.0, size=16)"
            )
            for label in ("ElastiCache", "EKS clusters"):
                lines.append(
                    f"s = new_slide('Title Only_1'); set_title(s, {label!r})"
                )
                lines.append(
                    "add_bullets(s, ["
                    "'Detail rows come from inventory when present.'"
                    "], 0.6, 2.0, 12.0, 4.0, size=16)"
                )
        else:
            lines.append(_insuff("Operational posture", "inventory", inv))
        return "\n".join(lines) + "\n"

    raise KeyError(f"unknown section_key={section_key}")
