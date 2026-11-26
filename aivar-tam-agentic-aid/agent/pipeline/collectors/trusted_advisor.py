"""Trusted Advisor collector (per account). Prefer trustedadvisor API; fallback Support."""

from __future__ import annotations

from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded

TaFactory = Callable[[str], Any]
SupportFactory = Callable[[str], Any]


def collect_trusted_advisor(
    *,
    ta_client_factory: TaFactory,
    support_client_factory: SupportFactory,
    account_ids: list[str],
) -> Result:
    per_account: dict[str, str] = {}
    checks: list[dict[str, Any]] = []

    for account_id in account_ids:
        def _run(aid: str = account_id) -> dict[str, Any]:
            # Prefer Trusted Advisor API; on access/region issues fall back to Support API.
            try:
                ta = ta_client_factory(aid)
                if hasattr(ta, "list_recommendations"):
                    items: list[dict[str, Any]] = []
                    token = None
                    while True:
                        kwargs: dict[str, Any] = {"maxResults": 100}
                        if token:
                            kwargs["nextToken"] = token
                        resp = ta.list_recommendations(**kwargs)
                        items.extend(
                            resp.get("recommendationSummaries") or resp.get("items") or []
                        )
                        token = resp.get("nextToken")
                        if not token:
                            break
                    return {"mode": "trustedadvisor", "items": items}
            except ClientError:
                pass
            except Exception:
                pass
            # Fallback: Support API Trusted Advisor checks (us-east-1)
            support = support_client_factory(aid)
            listed = support.describe_trusted_advisor_checks(language="en")
            return {
                "mode": "support",
                "items": listed.get("checks") or [],
            }

        result = guarded("trusted_advisor", reasons.TRUSTED_ADVISOR_HOW, _run)
        if result.status == "ok":
            per_account[account_id] = "ok"
            checks.extend(result.data.get("items") or [])  # type: ignore[union-attr]
        elif result.status == "insufficient":
            per_account[account_id] = "not_enabled"
        elif result.status == "denied":
            per_account[account_id] = "denied"
        else:
            per_account[account_id] = "error"

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={"items": checks, "per_account_status": per_account},
            per_account=per_account,
        )
    if all(v == "not_enabled" for v in per_account.values()):
        return Result(
            status="insufficient",
            reason=reasons.TRUSTED_ADVISOR,
            how_to_enable=reasons.TRUSTED_ADVISOR_HOW,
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
