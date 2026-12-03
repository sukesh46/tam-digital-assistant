"""Step Functions waitForTaskToken dispatcher → InvokeAgentRuntime (collect worker)."""

from __future__ import annotations

import json
import logging
import random
import re
import time
from typing import Any

import boto3
from botocore.exceptions import ClientError

from config.settings import load_settings

log = logging.getLogger(__name__)
log.setLevel(logging.INFO)

_SESSION_SAFE = re.compile(r"[^a-zA-Z0-9_-]")


def _session_id(job_id: str, account_id: str) -> str:
    raw = f"aivar-{job_id[:8]}-{account_id}"
    cleaned = _SESSION_SAFE.sub("-", raw)[:64]
    # AgentCore requires session id length >= 33
    if len(cleaned) < 33:
        cleaned = (cleaned + "-pad" + "0" * 40)[:40]
    return cleaned


_THROTTLE_CODES = frozenset({"ThrottlingException", "TooManyRequestsException", "Throttling"})


def _invoke_with_backoff(
    call: Any,
    *,
    attempts: int = 5,
    base_delay: float = 0.5,
    sleep: Any = time.sleep,
) -> Any:
    """Retry InvokeAgentRuntime on throttling with exponential backoff + jitter.

    New sessions are limited (25/s per account by default); the Map's
    MaxConcurrency already bounds how many start together, so a bounded retry is
    the right tool rather than a bucket shared across Lambda instances.
    """
    for attempt in range(attempts):
        try:
            return call()
        except ClientError as exc:
            code = (exc.response or {}).get("Error", {}).get("Code")
            if code not in _THROTTLE_CODES or attempt == attempts - 1:
                raise
            delay = base_delay * (2**attempt) * (0.5 + random.random() / 2)
            log.warning("invoke throttled attempt=%s delay=%.2fs", attempt + 1, delay)
            sleep(delay)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Event from SFN .waitForTaskToken:
      { taskToken, kind, account_id, job_id, tam_id, period, member_ids, ... }
    """
    token = event.get("taskToken") or event.get("TaskToken")
    if not token:
        raise ValueError("missing taskToken")

    settings = load_settings()
    runtime_arn = settings.AGENT_RUNTIME_ARN
    if not runtime_arn:
        raise RuntimeError("AGENT_RUNTIME_ARN not configured")

    job_id = str(event.get("job_id") or "")
    account_id = str(event.get("account_id") or "")

    payload = {
        "kind": event.get("kind") or "collect_account",
        "job_id": job_id,
        "tam_id": event.get("tam_id"),
        "account_id": account_id,
        "member_ids": event.get("member_ids") or [],
        "period": event.get("period") or {},
        "period_start": event.get("period_start"),
        "period_end": event.get("period_end"),
        "selected_ids": event.get("selected_ids") or [],
        "org_account_ids": event.get("org_account_ids"),
        "external_id_param": event.get("external_id_param") or "",
        "requested_by": event.get("requested_by") or "",
        "task_token": token,
    }
    client = boto3.client("bedrock-agentcore", region_name=settings.AWS_REGION)
    log.info(
        "action=invoke_collect_worker job_id=%s account=****%s kind=%s",
        job_id,
        account_id[-4:],
        payload["kind"],
    )
    _invoke_with_backoff(
        lambda: client.invoke_agent_runtime(
            agentRuntimeArn=runtime_arn,
            runtimeSessionId=_session_id(job_id, account_id),
            payload=json.dumps(payload).encode("utf-8"),
            qualifier="DEFAULT",
        )
    )
    # SFN waits on task token; worker calls SendTaskSuccess.
    return {"invoked": True, "job_id": job_id, "account_id": account_id}
