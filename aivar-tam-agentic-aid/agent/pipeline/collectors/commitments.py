"""Savings Plans / RI coverage & utilization (payer). Endpoint: us-east-1."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from agent.pipeline.collectors import contracts as C
from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import paginate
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
        truncated = False

        def _from_blocks(
            blocks: list[dict[str, Any]], metric_path: tuple[str, ...]
        ) -> dict[str, float]:
            out: dict[str, float] = {}
            for block in blocks:
                month = str(block.get("TimePeriod", {}).get("Start", ""))[:7]
                node: Any = block
                for key in metric_path:
                    node = (node or {}).get(key)
                try:
                    out[month] = float(node or 0)
                except (TypeError, ValueError):
                    out[month] = 0.0
            return out

        cov_page = paginate(
            ce,
            "get_savings_plans_coverage",
            result_key=C.CE_SP_COVERAGE_RESULT,
            token_in=C.CE_SP_COVERAGE_TOKEN_IN,
            token_out=C.CE_SP_COVERAGE_TOKEN_OUT,
            TimePeriod=time_period,
            Granularity="MONTHLY",
        )
        truncated = truncated or cov_page.truncated
        cov = _from_blocks(cov_page.items, C.CE_SP_COVERAGE_PCT_PATH)

        # GetSavingsPlansUtilization: no pagination token in the model.
        util_page = paginate(
            ce,
            "get_savings_plans_utilization",
            result_key=C.CE_SP_UTIL_RESULT,
            TimePeriod=time_period,
            Granularity="MONTHLY",
        )
        sputil = _from_blocks(util_page.items, C.CE_SP_UTIL_PCT_PATH)

        ri_page = paginate(
            ce,
            "get_reservation_utilization",
            result_key=C.CE_RI_UTIL_RESULT,
            token_in=C.CE_RI_UTIL_TOKEN_IN,
            token_out=C.CE_RI_UTIL_TOKEN_OUT,
            TimePeriod=time_period,
            Granularity="MONTHLY",
        )
        truncated = truncated or ri_page.truncated
        ri = _from_blocks(ri_page.items, C.CE_RI_UTIL_PCT_PATH)

        sp = sp_client_factory()
        plans_page = paginate(
            sp,
            "describe_savings_plans",
            result_key=C.SP_DESCRIBE_RESULT,
            token_in=C.SP_DESCRIBE_TOKEN_IN,
            token_out=C.SP_DESCRIBE_TOKEN_OUT,
        )
        truncated = truncated or plans_page.truncated
        plans = plans_page.items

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
            "truncated": truncated,
        }

    return guarded("commitments", reasons.COMMITMENTS_HOW, _run)
