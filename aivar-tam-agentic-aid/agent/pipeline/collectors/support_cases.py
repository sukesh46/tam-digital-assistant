"""Support cases collector (per account). Endpoint: us-east-1."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import paginate
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[str], Any]  # account_id -> client


def collect_support(
    *,
    client_factory: ClientFactory,
    account_ids: list[str],
    after: datetime,
) -> Result:
    per_account: dict[str, str] = {}
    all_cases: list[dict[str, Any]] = []
    any_truncated = False

    for account_id in account_ids:
        def _run(aid: str = account_id) -> dict[str, Any]:
            client = client_factory(aid)
            after_s = after.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            page = paginate(
                client,
                "describe_cases",
                result_key="cases",
                includeResolvedCases=True,
                includeCommunications=False,
                afterTime=after_s,
            )
            cases = []
            for case in page.items:
                row = dict(case)
                row["account_id"] = aid
                cases.append(row)
            return {"cases": cases, "truncated": page.truncated}

        result = guarded("support", reasons.SUPPORT_HOW, _run)
        if result.status == "ok":
            per_account[account_id] = "ok"
            all_cases.extend(result.data.get("cases") or [])  # type: ignore[union-attr]
            any_truncated = any_truncated or bool((result.data or {}).get("truncated"))
        elif result.status == "insufficient":
            per_account[account_id] = "not_enabled"
        elif result.status == "denied":
            per_account[account_id] = "denied"
        else:
            per_account[account_id] = "error"

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={
                "cases": all_cases,
                "per_account_status": per_account,
                "truncated": any_truncated,
            },
            per_account=per_account,
        )
    if all(v == "not_enabled" for v in per_account.values()):
        return Result(
            status="insufficient",
            reason=reasons.SUPPORT,
            how_to_enable=reasons.SUPPORT_HOW,
            per_account=per_account,
        )
    if all(v == "denied" for v in per_account.values()):
        return Result(
            status="denied",
            reason=reasons.DENIED,
            how_to_enable=reasons.DENIED_HOW,
            per_account=per_account,
        )
    return Result(
        status="error",
        reason=reasons.ERROR,
        how_to_enable=reasons.ERROR_HOW,
        per_account=per_account,
    )
