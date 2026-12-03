"""Collector Result envelope and guarded AWS error mapping."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from botocore.exceptions import ClientError, BotoCoreError

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import is_throttle_code, record_throttle

log = logging.getLogger(__name__)

Status = Literal["ok", "insufficient", "denied", "error"]

_NOT_ENABLED_MARKERS = (
    "not enabled",
    "not enrolled",
    "opt in",
    "opt-in",
    "is not subscribed",
    "no data",
    "data is unavailable",
)


@dataclass
class Result:
    status: Status
    data: dict[str, Any] | None = None
    reason: str = ""
    how_to_enable: str = ""
    per_account: dict[str, str] = field(default_factory=dict)
    duration_ms: int = 0


def classify_client_error(
    exc: ClientError,
    *,
    source_key: str,
    retries_exhausted: bool = False,
) -> tuple[Status, str, str]:
    err = (exc.response or {}).get("Error") or {}
    code = str(err.get("Code") or "")
    message = str(err.get("Message") or "")
    lower = message.lower()

    how = reasons.SOURCE_HOW.get(source_key, reasons.ERROR_HOW)
    insuff = reasons.SOURCE_INSUFFICIENT.get(source_key, reasons.ERROR)

    if code in {
        "ThrottlingException",
        "TooManyRequestsException",
        "Throttling",
        "LimitExceededException",  # Cost Explorer documented throttle
        "RequestLimitExceeded",  # EC2
    }:
        if retries_exhausted:
            return "error", reasons.ERROR, reasons.ERROR_HOW
        return "error", reasons.ERROR, reasons.ERROR_HOW

    if code in {"SubscriptionRequiredException"}:
        return "insufficient", insuff, how

    if code in {"DataUnavailableException"}:
        return "insufficient", insuff, how

    if code in {"AWSOrganizationsNotInUseException"}:
        return "insufficient", insuff, how

    if code in {"OptInRequired", "AuthFailure"}:
        return "insufficient", insuff, how

    if code in {
        "AccessDeniedException",
        "AccessDenied",
        "UnauthorizedOperation",
        "UnrecognizedClientException",
    }:
        if any(m in lower for m in _NOT_ENABLED_MARKERS):
            return "insufficient", insuff, how
        return "denied", reasons.DENIED, reasons.DENIED_HOW

    if any(m in lower for m in _NOT_ENABLED_MARKERS):
        return "insufficient", insuff, how

    return "error", reasons.ERROR, reasons.ERROR_HOW


def guarded(
    source_key: str,
    how_to_enable: str,
    fn: Callable[[], dict[str, Any]],
) -> Result:
    """Run fn(); map known AWS errors to a status. NEVER raise."""
    import time

    started = time.monotonic()
    try:
        data = fn()
        return Result(
            status="ok",
            data=data,
            how_to_enable=how_to_enable,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
    except ClientError as exc:
        if is_throttle_code(((exc.response or {}).get("Error") or {}).get("Code")):
            record_throttle()  # retries exhausted: lets the scheduler retry the source once
        status, reason, how = classify_client_error(exc, source_key=source_key)
        log.info(
            "collector_error source=%s status=%s code=%s",
            source_key,
            status,
            (exc.response or {}).get("Error", {}).get("Code"),
        )
        return Result(
            status=status,
            reason=reason,
            how_to_enable=how or how_to_enable,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
    except (BotoCoreError, TimeoutError, OSError) as exc:
        log.info("collector_transport_error source=%s err=%s", source_key, type(exc).__name__)
        return Result(
            status="error",
            reason=reasons.ERROR,
            how_to_enable=reasons.ERROR_HOW,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001 — collectors must never raise
        log.exception("collector_unexpected source=%s", source_key)
        return Result(
            status="error",
            reason=reasons.ERROR,
            how_to_enable=reasons.ERROR_HOW,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
