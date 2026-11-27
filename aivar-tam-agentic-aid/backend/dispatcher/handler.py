"""Step Functions waitForTaskToken dispatcher → InvokeAgentRuntime (collect worker)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import boto3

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
        "task_token": token,
    }
    client = boto3.client("bedrock-agentcore", region_name=settings.AWS_REGION)
    log.info(
        "action=invoke_collect_worker job_id=%s account=****%s kind=%s",
        job_id,
        account_id[-4:],
        payload["kind"],
    )
    client.invoke_agent_runtime(
        agentRuntimeArn=runtime_arn,
        runtimeSessionId=_session_id(job_id, account_id),
        payload=json.dumps(payload).encode("utf-8"),
        qualifier="DEFAULT",
    )
    # SFN waits on task token; worker calls SendTaskSuccess.
    return {"invoked": True, "job_id": job_id, "account_id": account_id}
