"""Trusted Advisor collector (per account). Prefer trustedadvisor API; fallback Support."""

from __future__ import annotations

import logging
from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import paginate
from agent.pipeline.collectors.base import Result, guarded

log = logging.getLogger(__name__)

# Only these mean "the trustedadvisor API is not usable here" and justify the
# definitions-only Support fallback. Throttling, 5xx and everything else must
# surface as errors instead of being masked by a weaker data source.
_FALLBACK_CODES = frozenset(
    {
        "AccessDeniedException",
        "AccessDenied",
        "UnrecognizedClientException",
        "SubscriptionRequiredException",
        "UnknownOperationException",
    }
)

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
    definitions_only = False
    any_truncated = False

    for account_id in account_ids:
        def _run(aid: str = account_id) -> dict[str, Any]:
            ta = ta_client_factory(aid)
            try:
                page = paginate(
                    ta,
                    "list_recommendations",
                    result_key="recommendationSummaries",
                )
                items = []
                for raw in page.items:
                    items.append(
                        {
                            "id": raw.get("id"),
                            "name": raw.get("name"),
                            "type": raw.get("type"),
                            "status": raw.get("status"),
                            "pillars": raw.get("pillars"),
                            "awsServices": raw.get("awsServices"),
                            "resourcesAggregates": raw.get("resourcesAggregates"),
                            "checkArn": raw.get("checkArn"),
                            "account_id": aid,
                        }
                    )
                return {
                    "mode": "trustedadvisor",
                    "definitions_only": False,
                    "items": items,
                    "truncated": page.truncated,
                }
            except ClientError as exc:
                code = ((exc.response or {}).get("Error") or {}).get("Code")
                if code not in _FALLBACK_CODES:
                    raise
                log.info(
                    "trusted_advisor_primary_failed account=%s code=%s; falling back to support definitions",
                    aid,
                    code,
                )
            # Fallback: Support API Trusted Advisor checks (definitions only — no status).
            support = support_client_factory(aid)
            listed = support.describe_trusted_advisor_checks(language="en")
            defs = []
            for check in listed.get("checks") or []:
                row = dict(check)
                row["account_id"] = aid
                defs.append(row)
            return {
                "mode": "support",
                "definitions_only": True,
                "items": defs,
                "truncated": False,
            }

        result = guarded("trusted_advisor", reasons.TRUSTED_ADVISOR_HOW, _run)
        if result.status == "ok":
            per_account[account_id] = "ok"
            checks.extend(result.data.get("items") or [])  # type: ignore[union-attr]
            definitions_only = definitions_only or bool(
                (result.data or {}).get("definitions_only")
            )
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
                "items": checks,
                "definitions_only": definitions_only,
                "per_account_status": per_account,
                "truncated": any_truncated,
            },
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
