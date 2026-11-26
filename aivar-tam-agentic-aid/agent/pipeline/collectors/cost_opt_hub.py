"""Cost Optimization Hub collector (payer). Endpoint: us-east-1."""

from __future__ import annotations

from typing import Any, Callable

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[], Any]


def collect_optimization(*, client_factory: ClientFactory) -> Result:
    def _run() -> dict[str, Any]:
        client = client_factory()
        items: list[dict[str, Any]] = []
        token = None
        while True:
            kwargs: dict[str, Any] = {"includeAllRecommendations": False, "maxResults": 100}
            if token:
                kwargs["nextToken"] = token
            resp = client.list_recommendations(**kwargs)
            items.extend(resp.get("items") or [])
            token = resp.get("nextToken")
            if not token:
                break
        total = 0.0
        rows: list[list[str]] = []
        for item in items:
            savings = float(item.get("estimatedMonthlySavings") or 0)
            total += savings
            rows.append(
                [
                    str(item.get("actionType") or item.get("recommendationId") or "—"),
                    str(item.get("currentResourceType") or "—"),
                    f"{savings:.2f}",
                ]
            )
        rows.sort(key=lambda r: float(r[2]), reverse=True)
        return {
            "total_monthly_savings_usd": total,
            "top_raw": rows[:12],
        }

    return guarded("optimization", reasons.OPTIMIZATION_HOW, _run)
