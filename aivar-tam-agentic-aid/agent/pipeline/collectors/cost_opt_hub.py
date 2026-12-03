"""Cost Optimization Hub collector (payer). Endpoint: us-east-1."""

from __future__ import annotations

from typing import Any, Callable

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import paginate
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[], Any]

_KEEP_FIELDS = (
    "recommendationId",
    "accountId",
    "region",
    "resourceId",
    "currentResourceType",
    "recommendedResourceType",
    "estimatedMonthlySavings",
    "estimatedSavingsPercentage",
    "actionType",
    "implementationEffort",
    "currencyCode",
)


def collect_optimization(*, client_factory: ClientFactory) -> Result:
    def _run() -> dict[str, Any]:
        client = client_factory()
        page = paginate(
            client,
            "list_recommendations",
            result_key="items",
            includeAllRecommendations=False,
        )
        by_id: dict[str, dict[str, Any]] = {}
        for item in page.items:
            rid = str(item.get("recommendationId") or "")
            # Dedupe by recommendationId; keep first occurrence.
            key = rid or f"anon-{len(by_id)}"
            if key in by_id and rid:
                continue
            by_id[key] = {f: item.get(f) for f in _KEEP_FIELDS}

        rows: list[dict[str, Any]] = list(by_id.values())
        total = 0.0
        for row in rows:
            try:
                total += float(row.get("estimatedMonthlySavings") or 0)
            except (TypeError, ValueError):
                pass
        rows.sort(
            key=lambda r: float(r.get("estimatedMonthlySavings") or 0),
            reverse=True,
        )
        # Legacy top_raw for slide_data until Phase 2 collation.
        top_raw: list[list[str]] = [
            [
                str(r.get("actionType") or r.get("recommendationId") or "—"),
                str(r.get("currentResourceType") or "—"),
                f"{float(r.get('estimatedMonthlySavings') or 0):.2f}",
            ]
            for r in rows
        ]
        return {
            "total_monthly_savings_usd": total,
            "recommendations": rows,
            "top_raw": top_raw,
            "truncated": page.truncated,
        }

    return guarded("optimization", reasons.OPTIMIZATION_HOW, _run)
