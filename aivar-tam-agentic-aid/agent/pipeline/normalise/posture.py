"""Presentation tables for the QBR posture slides (per-account roll-ups)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

Rows = list[dict[str, Any]]


def _by_account(rows: Rows) -> dict[str, Rows]:
    out: dict[str, Rows] = defaultdict(list)
    for r in rows:
        out[str(r.get("account_id") or "")].append(r)
    return dict(sorted(out.items()))


def ec2_posture_table(ec2: Rows) -> dict[str, Any]:
    rows = []
    for acct, items in _by_account([r for r in ec2 if r.get("state") == "running"]).items():
        rows.append(
            [
                acct,
                str(len(items)),
                str(sum(1 for r in items if r.get("imds_v2_required") is False)),
                str(sum(1 for r in items if r.get("architecture") == "arm64")),
                str(sum(1 for r in items if r.get("public_ip"))),
                str(len({r.get("az") for r in items if r.get("az")})),
            ]
        )
    return {
        "headers": ["Account", "Running", "IMDSv1 allowed", "Graviton", "Public IPv4", "AZs"],
        "rows": rows,
    }


def rds_table(rds: Rows) -> dict[str, Any]:
    rows = []
    for acct, items in _by_account(rds).items():
        standalone = [r for r in items if r.get("kind") == "instance" and not r.get("cluster_id")]
        rows.append(
            [
                acct,
                str(len(items)),
                str(sum(1 for r in standalone if not r.get("multi_az"))),
                str(sum(1 for r in items if r.get("kind") == "cluster" and not r.get("multi_az"))),
                str(sum(1 for r in items if not r.get("encrypted"))),
                str(sum(1 for r in items if r.get("public"))),
            ]
        )
    return {
        "headers": ["Account", "Databases", "No standby", "Clusters, 1 member", "Unencrypted", "Public"],
        "rows": rows,
    }


def eks_table(eks: Rows) -> dict[str, Any]:
    rows = [
        [
            str(r.get("account_id") or ""),
            str(r.get("region") or ""),
            str(r.get("name") or ""),
            str(r.get("version") or ""),
            "open to internet" if r.get("open_to_world") else ("public" if r.get("public_endpoint") else "private"),
            "off" if not r.get("log_types_enabled") else f"{r.get('log_types_enabled')} types",
        ]
        for r in sorted(eks, key=lambda r: (r.get("account_id"), r.get("region"), r.get("name")))
    ]
    return {"headers": ["Account", "Region", "Cluster", "Version", "API endpoint", "Control-plane logs"], "rows": rows}


def cache_table(cache: Rows) -> dict[str, Any]:
    rows = [
        [
            str(r.get("account_id") or ""),
            str(r.get("region") or ""),
            str(r.get("cluster_id") or ""),
            f"{r.get('engine') or ''} {r.get('engine_version') or ''}".strip(),
            str(r.get("az") or ""),
        ]
        for r in sorted(cache, key=lambda r: (r.get("account_id"), r.get("region"), r.get("cluster_id")))
    ]
    return {"headers": ["Account", "Region", "Cluster", "Engine", "AZ"], "rows": rows}


def network_table(nat: Rows, eips: Rows, lbs: Rows, sgs: Rows) -> dict[str, Any]:
    accounts = sorted({str(r.get("account_id") or "") for r in (*nat, *eips, *lbs, *sgs)})
    def count(rows: Rows, acct: str) -> str:
        return str(sum(1 for r in rows if str(r.get("account_id") or "") == acct))
    return {
        "headers": ["Account", "NAT gateways", "Idle Elastic IPs", "Internet-facing LBs", "Open admin/DB ports"],
        "rows": [[a, count(nat, a), count(eips, a), count(lbs, a), count(sgs, a)] for a in accounts],
    }
