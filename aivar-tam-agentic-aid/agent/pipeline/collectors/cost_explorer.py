"""Cost Explorer collector (payer scope). Endpoint: us-east-1."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[], Any]


def _paginate_ce(client: Any, op: str, **kwargs: Any) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    token = None
    calls = 0
    while True:
        params = dict(kwargs)
        if token:
            params["NextPageToken"] = token
        resp = getattr(client, op)(**params)
        calls += 1
        results.append(resp)
        token = resp.get("NextPageToken")
        if not token:
            break
    return results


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

        by_service_pages = _paginate_ce(
            client,
            "get_cost_and_usage",
            TimePeriod=time_period,
            Granularity="MONTHLY",
            Metrics=["AmortizedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
            **({"Filter": filt} if filt else {}),
        )
        by_account_pages = _paginate_ce(
            client,
            "get_cost_and_usage",
            TimePeriod=time_period,
            Granularity="MONTHLY",
            Metrics=["AmortizedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"}],
            **({"Filter": filt} if filt else {}),
        )
        total_pages = _paginate_ce(
            client,
            "get_cost_and_usage",
            TimePeriod=time_period,
            Granularity="MONTHLY",
            Metrics=["AmortizedCost"],
            **({"Filter": filt} if filt else {}),
        )

        def _series_from_grouped(pages: list[dict[str, Any]]) -> dict[str, Any]:
            categories: list[str] = []
            series: dict[str, list[float]] = {}
            for page in pages:
                for result in page.get("ResultsByTime") or []:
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
                        # pad if needed
                        while len(series[name]) < len(categories):
                            series[name].append(0.0)
                        series[name][idx] = amount
            return {"categories": categories, "series": series}

        def _total_series(pages: list[dict[str, Any]]) -> dict[str, Any]:
            categories: list[str] = []
            values: list[float] = []
            for page in pages:
                for result in page.get("ResultsByTime") or []:
                    month = str(result.get("TimePeriod", {}).get("Start", ""))[:7]
                    categories.append(month)
                    total = float(
                        (result.get("Total") or {})
                        .get("AmortizedCost", {})
                        .get("Amount", 0)
                    )
                    values.append(total)
            return {"categories": categories, "series": {"Total": values}}

        monthly = _total_series(total_pages)
        by_service = _series_from_grouped(by_service_pages)
        by_account = _series_from_grouped(by_account_pages)
        if not monthly["categories"]:
            raise _synthetic_insufficient()
        return {
            "monthly": monthly,
            "by_service_raw": by_service,
            "by_account_raw": by_account,
            "ce_calls": len(by_service_pages) + len(by_account_pages) + len(total_pages),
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
