"""Savings Plans / RI coverage & utilization (payer). Endpoint: us-east-1."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[], Any]


def collect_commitments(
    *,
    ce_client_factory: ClientFactory,
    sp_client_factory: ClientFactory,
    start: date,
    end: date,
) -> Result:
    def _run() -> dict[str, Any]:
        ce = ce_client_factory()
        time_period = {"Start": start.isoformat(), "End": end.isoformat()}
        months: list[str] = []
        sp_cov: list[float] = []
        sp_util: list[float] = []
        ri_util: list[float] = []

        def _monthly_metric(op: str, metric_path: tuple[str, ...]) -> dict[str, float]:
            out: dict[str, float] = {}
            token = None
            while True:
                kwargs: dict[str, Any] = {"TimePeriod": time_period, "Granularity": "MONTHLY"}
                if token:
                    kwargs["NextPageToken"] = token
                resp = getattr(ce, op)(**kwargs)
                for block in resp.get("CoveragesByTime") or resp.get("UtilizationsByTime") or []:
                    month = str(block.get("TimePeriod", {}).get("Start", ""))[:7]
                    node: Any = block
                    for key in metric_path:
                        node = (node or {}).get(key)
                    try:
                        out[month] = float(node or 0)
                    except (TypeError, ValueError):
                        out[month] = 0.0
                token = resp.get("NextPageToken")
                if not token:
                    break
            return out

        cov = _monthly_metric(
            "get_savings_plans_coverage",
            ("Coverage", "CoveragePercentage"),
        )
        sputil = _monthly_metric(
            "get_savings_plans_utilization",
            ("Utilization", "UtilizationPercentage"),
        )
        # RI utilization total percentage
        ri = _monthly_metric(
            "get_reservation_utilization",
            ("Total", "UtilizationPercentage"),
        )

        # Also list savings plans (empty is fine -> insufficient if all empty)
        sp = sp_client_factory()
        plans = sp.describe_savings_plans().get("savingsPlans") or []

        months = sorted(set(cov) | set(sputil) | set(ri))
        if not months and not plans:
            from botocore.exceptions import ClientError

            raise ClientError(
                {
                    "Error": {
                        "Code": "DataUnavailableException",
                        "Message": "no data",
                    }
                },
                "GetSavingsPlansCoverage",
            )
        for m in months:
            sp_cov.append(cov.get(m, 0.0))
            sp_util.append(sputil.get(m, 0.0))
            ri_util.append(ri.get(m, 0.0))
        return {
            "categories": months,
            "series": {
                "SP coverage %": sp_cov,
                "SP utilization %": sp_util,
                "RI utilization %": ri_util,
            },
            "savings_plans_count": len(plans),
        }

    return guarded("commitments", reasons.COMMITMENTS_HOW, _run)
