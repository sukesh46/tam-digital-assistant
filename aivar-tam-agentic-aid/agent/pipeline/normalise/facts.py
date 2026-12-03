"""Deterministic facts engine (C11): numbers the deck is allowed to state."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any, Iterable, Literal, Sequence

from agent.pipeline.normalise.formatters import format_money, format_pct

Direction = Literal["up", "down", "flat", "none"]
Severity = Literal["info", "watch", "act"]

# Tunable in one place (v2 §13.3).
# SKELETON: provisional — refine from production decks.
MOM_THRESHOLDS = {
    "flat_max": Decimal("2"),
    "watch_max": Decimal("10"),
}

KEY_AGE_DAYS = 365  # SKELETON: provisional — keys older than one year

# Capture the numeric token; allow currency/unit suffixes (K, M, %) without
# truncating decimals (e.g. "$11.0K" -> "11.0").
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?)(?:[KkMm%])?"
)
# Instance / resource labels that embed digits (m5.large, EKS 1.34).
_LABEL_NUM_RE = re.compile(
    r"(?:^|[^A-Za-z0-9])((?:[a-z]+\d+(?:\.[a-z0-9]+)?|\d+\.\d+))(?:[^A-Za-z0-9]|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    value: Decimal | None
    unit: str
    direction: Direction
    source: str
    severity: Severity
    accounts: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.value is not None:
            d["value"] = str(self.value)
        d["accounts"] = list(self.accounts)
        return d


def classify_mom(pct: Decimal) -> Direction:
    """Direction only: flat under flat_max, else up/down by sign."""
    if abs(pct) < MOM_THRESHOLDS["flat_max"]:
        return "flat"
    return "up" if pct > 0 else "down"


def mom_severity(pct: Decimal) -> Severity:
    mag = abs(pct)
    if mag < MOM_THRESHOLDS["flat_max"]:
        return "info"
    if mag < MOM_THRESHOLDS["watch_max"]:
        return "watch"
    return "act"


def build_cost_facts(
    *,
    monthly_totals: list[Decimal | None],
    months: list[str],
    by_service: dict[str, list[float]] | None = None,
    by_account: dict[str, list[float]] | None = None,
) -> list[Fact]:
    facts: list[Fact] = []
    if not monthly_totals:
        return facts

    latest_idx = None
    for i in range(len(monthly_totals) - 1, -1, -1):
        if monthly_totals[i] is not None:
            latest_idx = i
            break
    if latest_idx is None:
        return facts

    latest = monthly_totals[latest_idx]
    assert latest is not None
    month_label = months[latest_idx] if latest_idx < len(months) else ""
    suffix = f" ({month_label})" if month_label else ""
    facts.append(
        Fact(
            id="cost.latest_spend",
            text=f"Latest monthly spend is {format_money(float(latest))}{suffix}.",
            value=latest,
            unit="USD",
            direction="none",
            source="cost",
            severity="info",
        )
    )

    prev = None
    for i in range(latest_idx - 1, -1, -1):
        if monthly_totals[i] is not None and monthly_totals[i] != 0:
            prev = monthly_totals[i]
            break
    if prev is not None and prev != 0:
        mom = (latest - prev) * Decimal(100) / prev
        direction = classify_mom(mom)
        if direction == "flat":
            text = (
                f"Spend was roughly flat month over month "
                f"({format_pct(float(mom))}), at {format_money(float(latest))}."
            )
        else:
            verb = "rose" if direction == "up" else "fell"
            text = (
                f"Spend {verb} {format_pct(float(abs(mom)))} month over month, "
                f"to {format_money(float(latest))}."
            )
        facts.append(
            Fact(
                id="cost.mom_change",
                text=text,
                value=mom.quantize(Decimal("0.1")),
                unit="%",
                direction=direction,
                source="cost",
                severity=mom_severity(mom),
            )
        )

    # 3-month trend (latest three non-null points).
    window = [v for v in monthly_totals if v is not None][-3:]
    if len(window) >= 3 and window[0] != 0:
        trend = (window[-1] - window[0]) * Decimal(100) / window[0]
        facts.append(
            Fact(
                id="cost.trend_3m",
                text=(
                    f"Spend changed {format_pct(float(trend))} over the last "
                    f"three months with data."
                ),
                value=trend.quantize(Decimal("0.1")),
                unit="%",
                direction=classify_mom(trend),
                source="cost",
                severity=mom_severity(trend),
            )
        )

    if by_service and latest_idx is not None:
        svc_totals = {k: float((v[latest_idx] if latest_idx < len(v) else 0) or 0) for k, v in by_service.items()}
        grand = sum(svc_totals.values()) or 1.0
        top_svc, top_val = max(svc_totals.items(), key=lambda kv: kv[1])
        share = Decimal(str(100.0 * top_val / grand)).quantize(Decimal("0.1"))
        facts.append(
            Fact(
                id="cost.top_service_share",
                text=f"{top_svc} is {format_pct(float(share))} of latest monthly spend.",
                value=share,
                unit="%",
                direction="none",
                source="cost",
                severity="info",
            )
        )

    if by_account and latest_idx is not None:
        acct_totals = {
            k: float((v[latest_idx] if latest_idx < len(v) else 0) or 0)
            for k, v in by_account.items()
        }
        grand = sum(acct_totals.values()) or 1.0
        top_acct, top_val = max(acct_totals.items(), key=lambda kv: kv[1])
        share = Decimal(str(100.0 * top_val / grand)).quantize(Decimal("0.1"))
        facts.append(
            Fact(
                id="cost.top_account_share",
                text=f"Account {top_acct} is {format_pct(float(share))} of latest monthly spend.",
                value=share,
                unit="%",
                direction="none",
                source="cost",
                severity="info",
                accounts=(str(top_acct),),
            )
        )

    return facts


def build_commitment_facts(
    *,
    categories: list[str],
    series: dict[str, list[float]],
    aggregated: bool = True,
    per_account_series: dict[str, Any] | None = None,
) -> list[Fact]:
    facts: list[Fact] = []
    if not aggregated:
        facts.append(
            Fact(
                id="commitments.not_aggregated",
                text="SP/RI coverage varies by account; not aggregated.",
                value=None,
                unit="",
                direction="none",
                source="commitments",
                severity="info",
                accounts=tuple((per_account_series or {}).keys()),
            )
        )
        return facts

    def _latest(name: str) -> tuple[Decimal | None, str]:
        vals = series.get(name) or []
        for i in range(len(vals) - 1, -1, -1):
            if vals[i] is not None:
                label = categories[i] if i < len(categories) else ""
                return Decimal(str(vals[i])), label
        return None, ""

    cov, cov_m = _latest("SP coverage %")
    if cov is not None:
        facts.append(
            Fact(
                id="commitments.sp_coverage_latest",
                text=f"Latest Savings Plans coverage is {format_pct(float(cov))}"
                + (f" ({cov_m})." if cov_m else "."),
                value=cov,
                unit="%",
                direction="none",
                source="commitments",
                severity="info",
            )
        )
    util, util_m = _latest("SP utilization %")
    if util is not None:
        facts.append(
            Fact(
                id="commitments.sp_utilization_latest",
                text=f"Latest Savings Plans utilization is {format_pct(float(util))}"
                + (f" ({util_m})." if util_m else "."),
                value=util,
                unit="%",
                direction="none",
                source="commitments",
                severity="info",
            )
        )
    return facts


def build_optimization_facts(
    *,
    total_savings: Decimal | None,
    recommendation_count: int,
    top_action: str | None = None,
) -> list[Fact]:
    facts: list[Fact] = []
    if total_savings is None:
        return facts
    facts.append(
        Fact(
            id="optimization.total_monthly_savings",
            text=f"Deduped optimization opportunities total {format_money(float(total_savings))} per month.",
            value=total_savings,
            unit="USD",
            direction="none",
            source="optimization",
            severity="watch" if total_savings > 0 else "info",
        )
    )
    facts.append(
        Fact(
            id="optimization.recommendation_count",
            text=f"There are {recommendation_count} deduped optimization recommendations.",
            value=Decimal(recommendation_count),
            unit="count",
            direction="none",
            source="optimization",
            severity="info",
        )
    )
    if top_action:
        facts.append(
            Fact(
                id="optimization.top_action",
                text=f"The top action type by savings is {top_action}.",
                value=None,
                unit="",
                direction="none",
                source="optimization",
                severity="info",
            )
        )
    return facts


def build_inventory_facts(
    *,
    ec2_rows: Sequence[Sequence[Any]],
    data_rows: Sequence[Sequence[Any]],
) -> list[Fact]:
    facts: list[Fact] = []
    running = sum(1 for r in ec2_rows if len(r) > 4 and str(r[4]).lower() == "running")
    regions = {str(r[1]) for r in ec2_rows if len(r) > 1} | {
        str(r[1]) for r in data_rows if len(r) > 1
    }
    facts.append(
        Fact(
            id="inventory.running_instances",
            text=f"{running} EC2 instances are in the running state.",
            value=Decimal(running),
            unit="count",
            direction="none",
            source="inventory",
            severity="info",
        )
    )
    facts.append(
        Fact(
            id="inventory.regions_in_use",
            text=f"Inventory spans {len(regions)} Regions.",
            value=Decimal(len(regions)),
            unit="count",
            direction="none",
            source="inventory",
            severity="info",
        )
    )
    rds = sum(1 for r in data_rows if len(r) > 2 and str(r[2]) in {"RDS", "RDS-Aurora"})
    eks = sum(1 for r in data_rows if len(r) > 2 and str(r[2]) == "EKS")
    cache = sum(1 for r in data_rows if len(r) > 2 and str(r[2]) == "ElastiCache")
    facts.append(
        Fact(
            id="inventory.rds_count",
            text=f"{rds} RDS/Aurora resources were found.",
            value=Decimal(rds),
            unit="count",
            direction="none",
            source="inventory",
            severity="info",
        )
    )
    facts.append(
        Fact(
            id="inventory.eks_count",
            text=f"{eks} EKS clusters were found.",
            value=Decimal(eks),
            unit="count",
            direction="none",
            source="inventory",
            severity="info",
        )
    )
    facts.append(
        Fact(
            id="inventory.elasticache_count",
            text=f"{cache} ElastiCache clusters were found.",
            value=Decimal(cache),
            unit="count",
            direction="none",
            source="inventory",
            severity="info",
        )
    )
    # Family share (first token before '.')
    families: dict[str, int] = {}
    for r in ec2_rows:
        if len(r) > 3:
            fam = str(r[3]).split(".", 1)[0] or "unknown"
            families[fam] = families.get(fam, 0) + 1
    if families and running:
        top_fam, top_n = max(families.items(), key=lambda kv: kv[1])
        share = Decimal(str(100.0 * top_n / max(len(ec2_rows), 1))).quantize(Decimal("0.1"))
        facts.append(
            Fact(
                id="inventory.top_instance_family_share",
                text=f"Instance family {top_fam} is {format_pct(float(share))} of EC2 inventory.",
                value=share,
                unit="%",
                direction="none",
                source="inventory",
                severity="info",
            )
        )
    return facts


def _count_fact(
    fact_id: str, text: str, n: int, *, severity: Severity = "info",
    accounts: Sequence[str] = (),
) -> Fact:
    return Fact(
        id=fact_id,
        text=text,
        value=Decimal(n),
        unit="count",
        direction="none",
        source="inventory",
        severity=severity,
        accounts=tuple(sorted({str(a) for a in accounts if a})),
    )


def build_posture_facts(
    tables: dict[str, list[dict[str, Any]]], *, network_collected: bool
) -> list[Fact]:
    """QBR posture facts from account-stamped canonical tables (EC2/RDS/EKS/cache/network)."""
    facts: list[Fact] = []
    running = [r for r in tables.get("inventory.ec2_posture", []) if r.get("state") == "running"]
    if running:
        arm = sum(1 for r in running if r.get("architecture") == "arm64")
        pct = (Decimal(arm) * 100 / Decimal(len(running))).quantize(Decimal("0.1"))
        facts.append(
            Fact(
                id="inventory.graviton_share",
                text=f"{pct}% of running EC2 instances run on Graviton (arm64).",
                value=pct, unit="%", direction="none", source="inventory", severity="info",
            )
        )
        v1 = [r for r in running if r.get("imds_v2_required") is False]
        facts.append(
            _count_fact(
                "inventory.imdsv1_allowed",
                f"{len(v1)} running EC2 instances still allow IMDSv1.",
                len(v1), severity="act" if v1 else "info", accounts=[r["account_id"] for r in v1],
            )
        )
        pub = [r for r in running if r.get("public_ip")]
        facts.append(
            _count_fact(
                "inventory.public_ip_instances",
                f"{len(pub)} running EC2 instances have a public IPv4 address.",
                len(pub), severity="watch" if pub else "info", accounts=[r["account_id"] for r in pub],
            )
        )
        azs = {r.get("az") for r in running if r.get("az")}
        facts.append(
            _count_fact("inventory.azs_in_use", f"Running instances use {len(azs)} Availability Zones.", len(azs))
        )

    rds = tables.get("inventory.rds", [])
    if rds:
        nofail = [
            r for r in rds
            if (r.get("kind") == "instance" and not r.get("cluster_id") and not r.get("multi_az"))
            or (r.get("kind") == "cluster" and not r.get("multi_az"))
        ]
        facts.append(
            _count_fact(
                "inventory.rds_without_failover",
                f"{len(nofail)} of {len(rds)} databases have no standby or second cluster member.",
                len(nofail), severity="act" if nofail else "info", accounts=[r["account_id"] for r in nofail],
            )
        )
        unenc = [r for r in rds if not r.get("encrypted")]
        facts.append(
            _count_fact(
                "inventory.rds_unencrypted", f"{len(unenc)} databases are not encrypted at rest.",
                len(unenc), severity="act" if unenc else "info", accounts=[r["account_id"] for r in unenc],
            )
        )
        public = [r for r in rds if r.get("public")]
        facts.append(
            _count_fact(
                "inventory.rds_public", f"{len(public)} databases are publicly accessible.",
                len(public), severity="act" if public else "info", accounts=[r["account_id"] for r in public],
            )
        )

    eks = tables.get("inventory.eks", [])
    if eks:
        versions = sorted({str(r.get("version") or "unknown") for r in eks})
        facts.append(
            _count_fact("inventory.eks_clusters", f"{len(eks)} EKS clusters run Kubernetes {', '.join(versions)}.", len(eks))
        )
        exposed = [r for r in eks if r.get("open_to_world")]
        facts.append(
            _count_fact(
                "inventory.eks_open_endpoints",
                f"{len(exposed)} EKS API endpoints are open to the whole internet.",
                len(exposed), severity="act" if exposed else "info", accounts=[r["account_id"] for r in exposed],
            )
        )
        nolog = [r for r in eks if not r.get("log_types_enabled")]
        facts.append(
            _count_fact(
                "inventory.eks_logging_off", f"{len(nolog)} EKS clusters have no control-plane logging.",
                len(nolog), severity="watch" if nolog else "info", accounts=[r["account_id"] for r in nolog],
            )
        )

    cache = tables.get("inventory.cache", [])
    if cache:
        facts.append(_count_fact("inventory.cache_clusters", f"{len(cache)} ElastiCache clusters were found.", len(cache)))

    if network_collected:
        nat = tables.get("network.nat", [])
        eip = tables.get("network.idle_eip", [])
        lbs = tables.get("network.lb", [])
        sgs = tables.get("network.open_sg", [])
        facts.append(_count_fact("inventory.nat_gateways", f"{len(nat)} NAT gateways are running.", len(nat)))
        facts.append(
            _count_fact(
                "inventory.idle_eips", f"{len(eip)} Elastic IPs are allocated but not attached.",
                len(eip), severity="watch" if eip else "info", accounts=[r["account_id"] for r in eip],
            )
        )
        facts.append(
            _count_fact("inventory.internet_facing_lbs", f"{len(lbs)} load balancers are internet-facing.", len(lbs))
        )
        facts.append(
            _count_fact(
                "inventory.open_admin_sgs",
                f"{len(sgs)} security groups open admin or database ports to the internet.",
                len(sgs), severity="act" if sgs else "info", accounts=[r["account_id"] for r in sgs],
            )
        )
    return facts


def build_trusted_advisor_facts(
    *,
    items: Sequence[dict[str, Any]],
    definitions_only: bool = False,
) -> list[Fact]:
    if definitions_only:
        return [
            Fact(
                id="trusted_advisor.definitions_only",
                text="Trusted Advisor rows are check definitions only (no status).",
                value=None,
                unit="",
                direction="none",
                source="trusted_advisor",
                severity="watch",
            )
        ]
    by_status: dict[str, int] = {}
    by_pillar: dict[str, int] = {}
    for item in items:
        st = str(item.get("status") or "unknown")
        by_status[st] = by_status.get(st, 0) + 1
        pillars = item.get("pillars") or []
        if isinstance(pillars, list):
            for p in pillars:
                by_pillar[str(p)] = by_pillar.get(str(p), 0) + 1
    facts = [
        Fact(
            id="trusted_advisor.item_count",
            text=f"Trusted Advisor returned {len(items)} recommendations.",
            value=Decimal(len(items)),
            unit="count",
            direction="none",
            source="trusted_advisor",
            severity="info",
        )
    ]
    for st, n in sorted(by_status.items()):
        facts.append(
            Fact(
                id=f"trusted_advisor.status.{st}",
                text=f"{n} Trusted Advisor items have status {st}.",
                value=Decimal(n),
                unit="count",
                direction="none",
                source="trusted_advisor",
                severity="watch" if st.lower() in {"error", "warning", "red"} else "info",
            )
        )
    for pillar, n in sorted(by_pillar.items()):
        facts.append(
            Fact(
                id=f"trusted_advisor.pillar.{pillar}",
                text=f"{n} items map to pillar {pillar}.",
                value=Decimal(n),
                unit="count",
                direction="none",
                source="trusted_advisor",
                severity="info",
            )
        )
    return facts


def build_security_facts(*, iam_rows: Sequence[Sequence[Any]]) -> list[Fact]:
    facts: list[Fact] = []
    no_mfa = [
        str(r[0])
        for r in iam_rows
        if len(r) > 1 and str(r[1]).lower() in {"0", "false", "no"}
    ]
    # "—" / "unknown" means the status could not be read, which is not the same as
    # "MFA is off": report it separately instead of overstating the finding.
    unknown_status = [
        str(r[0])
        for r in iam_rows
        if (len(r) > 1 and str(r[1]).lower() in {"—", "unknown", ""})
        or (len(r) > 2 and str(r[2]).lower() == "unknown")
    ]
    root_keys = [
        str(r[0])
        for r in iam_rows
        if len(r) > 2 and str(r[2]).lower() in {"true", "yes", "1"}
    ]
    missing_pw = [
        str(r[0])
        for r in iam_rows
        if len(r) > 3 and str(r[3]).lower() == "missing"
    ]
    facts.append(
        Fact(
            id="security.accounts_without_root_mfa",
            text=f"{len(no_mfa)} accounts lack root MFA.",
            value=Decimal(len(no_mfa)),
            unit="count",
            direction="none",
            source="security",
            severity="act" if no_mfa else "info",
            accounts=tuple(no_mfa),
        )
    )
    if unknown_status:
        facts.append(
            Fact(
                id="security.root_status_unknown",
                text=f"Root MFA or access-key status could not be read for {len(unknown_status)} accounts.",
                value=Decimal(len(unknown_status)),
                unit="count",
                direction="none",
                source="security",
                severity="watch",
                accounts=tuple(unknown_status),
            )
        )
    facts.append(
        Fact(
            id="security.accounts_with_root_keys",
            text=f"{len(root_keys)} accounts have active root access keys.",
            value=Decimal(len(root_keys)),
            unit="count",
            direction="none",
            source="security",
            severity="act" if root_keys else "info",
            accounts=tuple(root_keys),
        )
    )
    facts.append(
        Fact(
            id="security.accounts_missing_password_policy",
            text=f"{len(missing_pw)} accounts are missing a password policy.",
            value=Decimal(len(missing_pw)),
            unit="count",
            direction="none",
            source="security",
            severity="watch" if missing_pw else "info",
            accounts=tuple(missing_pw),
        )
    )
    return facts


def build_support_facts(*, cases: Sequence[dict[str, Any]]) -> list[Fact]:
    facts: list[Fact] = []
    open_n = sum(
        1
        for c in cases
        if str(c.get("status") or "").lower() not in {"resolved", "closed"}
    )
    facts.append(
        Fact(
            id="support.case_count",
            text=f"There are {len(cases)} support cases in the window.",
            value=Decimal(len(cases)),
            unit="count",
            direction="none",
            source="support",
            severity="info",
        )
    )
    facts.append(
        Fact(
            id="support.open_count",
            text=f"{open_n} support cases are still open.",
            value=Decimal(open_n),
            unit="count",
            direction="none",
            source="support",
            severity="watch" if open_n else "info",
        )
    )
    by_sev: dict[str, int] = {}
    by_cat: dict[str, int] = {}
    for c in cases:
        sev = str(c.get("severityCode") or c.get("severity") or "unknown")
        by_sev[sev] = by_sev.get(sev, 0) + 1
        cat = str(c.get("categoryCode") or c.get("category") or "other")
        by_cat[cat] = by_cat.get(cat, 0) + 1
    if by_sev and cases:
        top_sev, n = max(by_sev.items(), key=lambda kv: kv[1])
        share = Decimal(str(100.0 * n / len(cases))).quantize(Decimal("0.1"))
        facts.append(
            Fact(
                id="support.top_severity_share",
                text=f"Severity {top_sev} is {format_pct(float(share))} of cases.",
                value=share,
                unit="%",
                direction="none",
                source="support",
                severity="info",
            )
        )
    if by_cat:
        top_cat, n = max(by_cat.items(), key=lambda kv: kv[1])
        facts.append(
            Fact(
                id="support.top_category",
                text=f"The most common support category is {top_cat} ({n} cases).",
                value=Decimal(n),
                unit="count",
                direction="none",
                source="support",
                severity="info",
            )
        )
    return facts


def build_cross_account_facts(
    *,
    refs: Sequence[dict[str, Any]],
) -> list[Fact]:
    """Facts for the cross_account section (grouped; never raw item dumps)."""
    facts: list[Fact] = []
    # Exclude self (collectors already drop self; belt-and-braces).
    usable = [r for r in refs if str(r.get("kind") or "") != "self"]
    dst_accounts = {str(r.get("dst_account") or "") for r in usable if r.get("dst_account")}
    outside = {
        str(r.get("dst_account") or "")
        for r in usable
        if str(r.get("kind") or "")
        in {"same_org_out_of_scope", "external_org", "unknown", "aws_owned"}
    }
    external = sum(1 for r in usable if str(r.get("kind") or "") == "external_org")
    unverified = sum(1 for r in usable if str(r.get("kind") or "") == "unknown")
    link_count = len(usable)
    facts.append(
        Fact(
            id="cross_account.outside_selection",
            text=(
                f"{len(outside)} accounts outside the selection are referenced "
                f"through {link_count} links "
                f"({external} external, {unverified} unverified)."
            ),
            value=Decimal(len(outside)),
            unit="count",
            direction="none",
            source="cross_account",
            severity="watch" if outside else "info",
        )
    )
    facts.append(
        Fact(
            id="cross_account.link_count",
            text=f"{link_count} cross-account reference links were detected.",
            value=Decimal(link_count),
            unit="count",
            direction="none",
            source="cross_account",
            severity="info",
        )
    )
    facts.append(
        Fact(
            id="cross_account.destination_count",
            text=f"References point at {len(dst_accounts)} distinct destination accounts.",
            value=Decimal(len(dst_accounts)),
            unit="count",
            direction="none",
            source="cross_account",
            severity="info",
        )
    )
    return facts


def build_coverage_facts(
    *,
    accounts_ok: int,
    accounts_total: int,
    sources_ok: int,
    sources_total: int,
) -> list[Fact]:
    return [
        Fact(
            id="coverage.accounts_read",
            text=f"{accounts_ok} of {accounts_total} accounts could be read.",
            value=Decimal(accounts_ok),
            unit="count",
            direction="none",
            source="coverage",
            severity="watch" if accounts_ok < accounts_total else "info",
        ),
        Fact(
            id="coverage.sources_ok",
            text=f"{sources_ok} of {sources_total} sources returned ok.",
            value=Decimal(sources_ok),
            unit="count",
            direction="none",
            source="coverage",
            severity="watch" if sources_ok < sources_total else "info",
        ),
    ]


def extract_numeric_tokens(text: str) -> set[str]:
    return {m.group(1).replace(",", "") for m in _NUM_RE.finditer(text or "")}


def extract_label_numeric_tokens(labels: Iterable[str]) -> set[str]:
    allowed: set[str] = set()
    for label in labels:
        for m in _NUM_RE.finditer(label or ""):
            allowed.add(m.group(1).replace(",", ""))
        for m in _LABEL_NUM_RE.finditer(label or ""):
            allowed.add(m.group(1))
    return {a for a in allowed if a not in {"", "-", "."}}


def _fact_allowlist(facts: list[Fact]) -> set[str]:
    allowed: set[str] = set()
    for fact in facts:
        allowed |= extract_numeric_tokens(fact.text)
        if fact.value is not None:
            allowed.add(str(fact.value))
            s = str(fact.value)
            if "." in s:
                allowed.add(s.rstrip("0").rstrip("."))
    return {a for a in allowed if a not in {"", "-", "."}}


def find_invented_numbers(
    text: str,
    facts: list[Fact],
    *,
    data_labels: Iterable[str] | None = None,
) -> list[str]:
    """Numeric tokens in ``text`` that no fact or resource label supports."""
    allowed = _fact_allowlist(facts)
    if data_labels:
        allowed |= extract_label_numeric_tokens(data_labels)
    found = extract_numeric_tokens(text)
    found = {n for n in found if not re.fullmatch(r"20\d{2}", n)}
    return sorted(found - allowed)


def validate_insight_numbers(
    text: str,
    facts: list[Fact],
    *,
    data_labels: Iterable[str] | None = None,
) -> tuple[bool, str]:
    """Return (ok, text). On hallucination, replace with the first fact text.

    Allows digits that appear in facts (including formatted money like $12.3K → 12.3)
    and digits inside resource labels (m5.large, EKS 1.34). Years 20xx are allowed.
    """
    if not find_invented_numbers(text, facts, data_labels=data_labels):
        return True, text
    if facts:
        return False, facts[0].text
    return False, ""


def guard_insight_list(
    insights: Sequence[str],
    facts: list[Fact],
    *,
    data_labels: Iterable[str] | None = None,
) -> list[str]:
    """Apply validate_insight_numbers to each insight bullet (snippet path)."""
    out: list[str] = []
    for line in insights:
        ok, cleaned = validate_insight_numbers(line, facts, data_labels=data_labels)
        out.append(cleaned if cleaned else line)
        _ = ok
    return out
