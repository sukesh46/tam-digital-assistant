"""Region discovery: full enabled set, optional CE spend hints for priority only."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

log = logging.getLogger(__name__)

_OPT_IN_OK = frozenset({None, "opt-in-not-required", "opted-in"})


def enabled_regions(session: Any, *, home_region: str | None = None) -> list[str]:
    """Return every opted-in Region, sorted for stable fan-out order.

    ``home_region`` is only used as a fallback when DescribeRegions returns nothing.
    Concurrency caps must NOT slice this list (D3).
    """
    ec2 = session.client("ec2", region_name=home_region or "us-east-1")
    resp = ec2.describe_regions(AllRegions=False)
    names = [
        str(r["RegionName"])
        for r in (resp.get("Regions") or [])
        if r.get("OptInStatus") in _OPT_IN_OK and r.get("RegionName")
    ]
    if not names and home_region:
        names = [home_region]
    return sorted(names)


def region_hints(
    ce_client: Any,
    *,
    start: date,
    end: date,
) -> list[str]:
    """Prioritise Regions that show Cost Explorer spend — never gate the scan.

    Docs are ambiguous on REGION + COST_AND_USAGE context; failure → empty hints.
    """
    try:
        values: list[str] = []
        token = None
        while True:
            kwargs: dict[str, Any] = {
                "TimePeriod": {"Start": start.isoformat(), "End": end.isoformat()},
                "Dimension": "REGION",
                "Context": "COST_AND_USAGE",
            }
            if token:
                kwargs["NextPageToken"] = token
            resp = ce_client.get_dimension_values(**kwargs)
            for entry in resp.get("DimensionValues") or []:
                val = entry.get("Value")
                if val:
                    values.append(str(val))
            token = resp.get("NextPageToken")
            if not token:
                break
        return values
    except Exception as exc:  # noqa: BLE001 — hints are best-effort only
        log.info("region_hints_unavailable err=%s", type(exc).__name__)
        return []


def prioritise_regions(enabled: list[str], hints: list[str]) -> list[str]:
    """Stable order: hinted Regions first (preserving hint order), then the rest sorted."""
    enabled_set = set(enabled)
    seen: set[str] = set()
    ordered: list[str] = []
    for h in hints:
        if h in enabled_set and h not in seen:
            ordered.append(h)
            seen.add(h)
    for r in enabled:
        if r not in seen:
            ordered.append(r)
            seen.add(r)
    return ordered
