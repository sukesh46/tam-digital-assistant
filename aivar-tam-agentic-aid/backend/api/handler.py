"""API Lambda entrypoint (HTTP API)."""

from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import unquote

import boto3

from backend.api.jobs import create_job, get_job, mark_failed, with_stalled
from backend.api.models import new_runtime_session_id, validate_job_request
from backend.api.portfolio import get_caller, portfolio_response
from backend.api.validate import ValidationError, validate_job_payload
from config.settings import load_settings

log = logging.getLogger(__name__)
log.setLevel(logging.INFO)


def _resp(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, default=str),
    }


def _path(event: dict[str, Any]) -> str:
    return event.get("rawPath") or event.get("path") or ""


def _method(event: dict[str, Any]) -> str:
    return (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()


def _normalize_period(period: dict[str, Any]) -> tuple[str, str]:
    return str(period.get("start") or ""), str(period.get("end") or "")


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    settings = load_settings()
    method = _method(event)
    path = _path(event)
    log.info("api method=%s path=%s", method, path)

    if method == "GET" and path.rstrip("/").endswith("/health"):
        return _resp(
            200,
            {
                "ok": True,
                "status": "ok",
                "model_id": settings.display_model_id,
                "model_provider": settings.MODEL_PROVIDER,
                "region": settings.AWS_REGION,
                "execution_mode": settings.EXECUTION_MODE,
                "max_accounts": settings.MAX_ACCOUNTS_PER_JOB,
            },
        )

    caller = get_caller(event)

    if method == "GET" and path.rstrip("/").endswith("/portfolio"):
        body = portfolio_response(caller)
        # Legacy flat list kept for the current SPA until Phase 9.
        body["account_ids"] = caller.account_ids
        return _resp(200, body)

    if method == "POST" and path.rstrip("/").endswith("/jobs"):
        try:
            body = json.loads(event.get("body") or "{}")
            period = body.get("period") or {}
            start, end = _normalize_period(period)

            if body.get("customer_id") or "member_account_ids" in body:
                validated = validate_job_payload(
                    customer_id=str(body.get("customer_id") or ""),
                    management_id=body.get("management_id"),
                    member_account_ids=list(body.get("member_account_ids") or []),
                    period_start=start,
                    period_end=end,
                    customer_name=str(body.get("customer_name") or ""),
                    customers=caller.customers,
                    report_type=body.get("report_type"),
                )
                account_ids = list(validated["member_account_ids"])
            else:
                # Legacy Mode-2-only body: {account_ids, period, customer_name}
                from agent.pipeline.reports import normalize_report_type

                try:
                    report_type = normalize_report_type(body.get("report_type"))
                except ValueError:
                    return _resp(
                        400,
                        {
                            "error": "report_type must be 'sbr' or 'qbr'",
                            "code": "invalid_report_type",
                            "offending_ids": [],
                        },
                    )
                legacy = validate_job_request(
                    account_ids=list(body.get("account_ids") or []),
                    period_start=start,
                    period_end=end,
                    customer_name=str(body.get("customer_name") or ""),
                    portfolio_ids=caller.account_ids,
                )
                validated = {
                    "customer_id": (
                        caller.customers[0].customer_id if caller.customers else "cust-default"
                    ),
                    "customer_name": legacy["customer_name"],
                    "mode": 2,
                    "management_id": None,
                    "member_account_ids": legacy["account_ids"],
                    "period": legacy["period"],
                    "report_type": report_type,
                }
                account_ids = list(legacy["account_ids"])
        except ValidationError as exc:
            return _resp(
                exc.http_status,
                {
                    "error": str(exc),
                    "code": exc.code,
                    "offending_ids": exc.offending_ids,
                },
            )
        except PermissionError as exc:
            return _resp(403, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            return _resp(400, {"error": str(exc)})

        job_id = create_job(
            tam_id=caller.tam_id,
            customer_name=validated["customer_name"],
            account_ids=account_ids,
            period=validated["period"],
            report_type=str(validated.get("report_type") or "sbr"),
        )
        return _invoke_runtime(job_id, caller.tam_id, validated, account_ids)

    parts = [p for p in path.split("/") if p]
    if "jobs" in parts:
        idx = parts.index("jobs")
        if idx + 1 < len(parts):
            job_id = unquote(parts[idx + 1])
            job = get_job(job_id)
            if not job or job.get("tam_id") != caller.tam_id:
                return _resp(404, {"error": "not found"})
            if method == "GET" and (idx + 2 >= len(parts)):
                return _resp(200, with_stalled(job))
            if method == "GET" and idx + 2 < len(parts) and parts[idx + 2] == "download":
                if job.get("status") != "succeeded":
                    return _resp(409, {"error": "job not ready"})
                key = (job.get("result") or {}).get("s3_key")
                if not key:
                    return _resp(404, {"error": "missing artefact"})
                s3 = boto3.client(
                    "s3",
                    region_name=settings.AWS_REGION,
                    endpoint_url=f"https://s3.{settings.AWS_REGION}.amazonaws.com",
                )
                filename = key.rsplit("/", 1)[-1].replace('"', "")
                url = s3.generate_presigned_url(
                    "get_object",
                    Params={
                        "Bucket": settings.OUTPUT_BUCKET,
                        "Key": key,
                        "ResponseContentDisposition": f"attachment; filename={filename}",
                    },
                    ExpiresIn=900,
                )
                return _resp(200, {"url": url})

    return _resp(404, {"error": "not found"})


def _invoke_runtime(
    job_id: str,
    tam_id: str,
    validated: dict[str, Any],
    account_ids: list[str],
) -> dict[str, Any]:
    settings = load_settings()
    arn = settings.AGENT_RUNTIME_ARN
    if not arn:
        mark_failed(job_id, "runtime not configured")
        return _resp(500, {"error": "runtime not configured", "job_id": job_id})
    client = boto3.client("bedrock-agentcore", region_name=settings.AWS_REGION)
    payload = {
        "job_id": job_id,
        "tam_id": tam_id,
        "customer_id": validated.get("customer_id"),
        "mode": validated.get("mode", 2),
        "management_id": validated.get("management_id"),
        "member_account_ids": validated.get("member_account_ids") or account_ids,
        # Legacy key still consumed by the current orchestrator.
        "account_ids": account_ids,
        "period": validated["period"],
        "customer_name": validated["customer_name"],
        "report_type": validated.get("report_type") or "sbr",
    }
    try:
        client.invoke_agent_runtime(
            agentRuntimeArn=arn,
            runtimeSessionId=new_runtime_session_id(job_id),
            payload=json.dumps(payload).encode("utf-8"),
            qualifier="DEFAULT",
        )
    except Exception:  # noqa: BLE001
        log.exception("invoke_agent_runtime failed")
        mark_failed(job_id, "failed to start review")
        return _resp(502, {"error": "failed to start review", "job_id": job_id})
    return _resp(202, {"job_id": job_id})
