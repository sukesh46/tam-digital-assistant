"""Cost Explorer collector (payer scope). Endpoint: us-east-1."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from agent.pipeline.collectors import contracts as C
from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import paginate
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[], Any]


def collect_cost(
    *,
    client_factory: ClientFactory,
    account_ids: list[str],
    start: date,
    end: date,
) -> Result:
    """MONTHLY AmortizedCost by SERVICE and LINKED_ACCOUNT for portfolio accounts."""

    def _run() -> dict[str, Any]:
        client = client_factory()
        time_period = {
            "Start": start.isoformat(),
            "End": end.isoformat(),
        }
        filt: dict[str, Any] | None = None
        if account_ids:
            filt = {"Dimensions": {"Key": "LINKED_ACCOUNT", "Values": account_ids}}
        base_kwargs: dict[str, Any] = {
            "TimePeriod": time_period,
            "Granularity": "MONTHLY",
            "Metrics": ["AmortizedCost"],
        }
        if filt:
            base_kwargs["Filter"] = filt

        by_service = paginate(
            client,
            "get_cost_and_usage",
            result_key=C.CE_COST_USAGE_RESULT,
            token_in=C.CE_COST_USAGE_TOKEN_IN,
            token_out=C.CE_COST_USAGE_TOKEN_OUT,
            GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
            **base_kwargs,
        )
        by_account = paginate(
            client,
            "get_cost_and_usage",
            result_key=C.CE_COST_USAGE_RESULT,
            token_in=C.CE_COST_USAGE_TOKEN_IN,
            token_out=C.CE_COST_USAGE_TOKEN_OUT,
            GroupBy=[{"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"}],
            **base_kwargs,
        )
        total = paginate(
            client,
            "get_cost_and_usage",
            result_key=C.CE_COST_USAGE_RESULT,
            token_in=C.CE_COST_USAGE_TOKEN_IN,
            token_out=C.CE_COST_USAGE_TOKEN_OUT,
            **base_kwargs,
        )

        def _series_from_grouped(results: list[dict[str, Any]]) -> dict[str, Any]:
            categories: list[str] = []
            series: dict[str, list[float]] = {}
            for result in results:
                month = str(result.get("TimePeriod", {}).get("Start", ""))[:7]
                if month not in categories:
                    categories.append(month)
                    for key in series:
                        series[key].append(0.0)
                idx = categories.index(month)
                for group in result.get("Groups") or []:
                    keys = group.get("Keys") or ["Unknown"]
                    name = keys[0]
                    amount = float(
                        (group.get("Metrics") or {})
                        .get("AmortizedCost", {})
                        .get("Amount", 0)
                    )
                    if name not in series:
                        series[name] = [0.0] * len(categories)
                    while len(series[name]) < len(categories):
                        series[name].append(0.0)
                    series[name][idx] = amount
            return {"categories": categories, "series": series}

        def _total_series(results: list[dict[str, Any]]) -> dict[str, Any]:
            categories: list[str] = []
            values: list[float] = []
            for result in results:
                month = str(result.get("TimePeriod", {}).get("Start", ""))[:7]
                categories.append(month)
                amount = float(
                    (result.get("Total") or {})
                    .get("AmortizedCost", {})
                    .get("Amount", 0)
                )
                values.append(amount)
            return {"categories": categories, "series": {"Total": values}}

        monthly = _total_series(total.items)
        by_service_raw = _series_from_grouped(by_service.items)
        by_account_raw = _series_from_grouped(by_account.items)
        if not monthly["categories"]:
            raise _synthetic_insufficient()
        truncated = by_service.truncated or by_account.truncated or total.truncated
        return {
            "monthly": monthly,
            "by_service_raw": by_service_raw,
            "by_account_raw": by_account_raw,
            "ce_calls": by_service.pages + by_account.pages + total.pages,
            "truncated": truncated,
        }

    return guarded("cost", reasons.COST_EXPLORER_HOW, _run)


def _synthetic_insufficient() -> Exception:
    from botocore.exceptions import ClientError

    return ClientError(
        {
            "Error": {
                "Code": "DataUnavailableException",
                "Message": "Cost Explorer is not enabled in this account or has no data yet.",
            }
        },
        "GetCostAndUsage",
    )
