"""API Lambda entrypoint (HTTP API)."""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any
from urllib.parse import unquote

import boto3

from backend.api.jobs import create_job, get_job, mark_failed, with_stalled
from backend.api.models import new_runtime_session_id, validate_job_request
from backend.api.portfolio import CustomerRef, Caller, get_caller
from backend.api.registry import (
    load_registry_store,
    registry_maps,
    registry_to_legacy_portfolio,
    resolve_management_mode,
    sanitize_requested_by,
)
from backend.api.validate import ValidationError, validate_job_payload
from config.settings import load_settings

log = logging.getLogger(__name__)
log.setLevel(logging.INFO)


def _json_default(value: Any) -> Any:
    """DynamoDB returns numbers as Decimal; emit real JSON numbers (not strings)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value)


def _resp(
    status: int,
    body: dict[str, Any] | str,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    out_headers = {"content-type": "application/json"}
    if headers:
        out_headers.update(headers)
    if isinstance(body, str):
        payload = body
    else:
        payload = json.dumps(body, default=_json_default)
    return {
        "statusCode": status,
        "headers": out_headers,
        "body": payload,
    }


def _path(event: dict[str, Any]) -> str:
    return event.get("rawPath") or event.get("path") or ""


def _method(event: dict[str, Any]) -> str:
    return (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()


def _headers(event: dict[str, Any]) -> dict[str, str]:
    raw = event.get("headers") or {}
    return {str(k).lower(): str(v) for k, v in raw.items()}


def _normalize_period(period: dict[str, Any]) -> tuple[str, str]:
    return str(period.get("start") or ""), str(period.get("end") or "")


def _customers_from_registry(registry: dict[str, Any]) -> list[CustomerRef]:
    out: list[CustomerRef] = []
    for org in registry.get("organisations") or []:
        out.append(
            CustomerRef(
                customer_id=str(org.get("org_id")),
                customer_name=str(org.get("display_name") or org.get("org_id")),
                management_id=(
                    str(org["management_id"]) if org.get("management_id") else None
                ),
                member_account_ids=[
                    str(a["account_id"]) for a in (org.get("accounts") or [])
                ],
            )
        )
    return out


def _etag_matches(header: str, etag: str) -> bool:
    """If-None-Match: a list of (possibly weak) validators, or ``*``."""
    value = (header or "").strip()
    if not value:
        return False
    if value == "*":
        return True
    wanted = etag.strip('"')
    for part in value.split(","):
        tag = part.strip()
        if tag.startswith("W/"):
            tag = tag[2:]
        if tag.strip('"') == wanted:
            return True
    return False


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    settings = load_settings()
    method = _method(event)
    path = _path(event)
    hdrs = _headers(event)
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

    # Standing registry (Phase 7). Prefer over per-TAM portfolios.
    if method == "GET" and path.rstrip("/").endswith("/registry"):
        try:
            store = load_registry_store()
            # The ETag is the registry version: a cheap single-item read decides
            # whether the (scanning) list call is needed at all.
            version, _ = store.get_version()
            etag = f"\"{version}\""
            if _etag_matches(hdrs.get("if-none-match", ""), etag):
                return _resp(304, "", headers={"ETag": etag})
            body = store.list_registry()
        except PermissionError as exc:
            return _resp(403, {"error": str(exc), "code": "registry_access_denied"})
        return _resp(200, body, headers={"ETag": f"\"{body.get('version', 0)}\""})

    # Only job creation and the legacy /portfolio need the account catalogue. Job
    # polling (every 2s per open tab) and downloads only need who is asking, so they
    # must not scan the registry or query portfolios on every request.
    needs_catalogue = (method == "POST" and path.rstrip("/").endswith("/jobs")) or (
        method == "GET" and path.rstrip("/").endswith("/portfolio")
    )
    registry_body: dict[str, Any] | None = None
    if not needs_catalogue:
        caller = Caller(tam_id=settings.DEFAULT_TAM_ID, customers=[])
    else:
        caller = get_caller(event)
        try:
            store = load_registry_store()
            registry_body = store.list_registry()
            if registry_body.get("organisations"):
                caller = Caller(
                    tam_id=caller.tam_id,
                    customers=_customers_from_registry(registry_body),
                )
        except PermissionError as exc:
            log.error("registry load failed: %s", exc)
            if path.rstrip("/").endswith("/portfolio"):
                return _resp(403, {"error": str(exc), "code": "registry_access_denied"})
            # Jobs still need a caller; fall through to portfolio-only if present.

    if method == "GET" and path.rstrip("/").endswith("/portfolio"):
        if registry_body is not None:
            body = registry_to_legacy_portfolio(registry_body, tam_id=caller.tam_id)
            return _resp(200, body)
        from backend.api.portfolio import portfolio_response

        body = portfolio_response(caller)
        body["account_ids"] = caller.account_ids
        body["deprecated"] = True
        return _resp(200, body)

    if method == "POST" and path.rstrip("/").endswith("/jobs"):
        try:
            body = json.loads(event.get("body") or "{}")
            period = body.get("period") or {}
            start, end = _normalize_period(period)
            try:
                requested_by = sanitize_requested_by(body.get("requested_by"))
            except ValueError as exc:
                return _resp(
                    400,
                    {"error": str(exc), "code": "bad_requested_by", "offending_ids": []},
                )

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

            # Phase 7.5 — management mode from registry rules (overrides bare Mode 1).
            use_mgmt = bool(body.get("use_management"))
            if "use_management" not in body:
                # Legacy: presence of management_id means opted in.
                use_mgmt = bool(validated.get("management_id"))
            if registry_body is not None:
                org_by_id, account_to_org = registry_maps(registry_body)
                mode_res = resolve_management_mode(
                    use_management=use_mgmt,
                    selected_account_ids=account_ids,
                    org_by_id=org_by_id,
                    account_to_org=account_to_org,
                )
                validated["mode"] = mode_res.mode
                validated["management_id"] = mode_res.management_id
                validated["mode_reason"] = mode_res.mode_reason
            else:
                validated.setdefault("mode_reason", None)

            if requested_by:
                log.info("job_requested_by=%s", requested_by)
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
            requested_by=requested_by,
            mode=int(validated.get("mode") or 2),
            mode_reason=validated.get("mode_reason"),
            management_id=validated.get("management_id"),
        )
        return _invoke_runtime(job_id, caller.tam_id, validated, account_ids, requested_by)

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
    requested_by: str = "",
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
        "mode_reason": validated.get("mode_reason"),
        "management_id": validated.get("management_id"),
        "member_account_ids": validated.get("member_account_ids") or account_ids,
        # Legacy key still consumed by the current orchestrator.
        "account_ids": account_ids,
        "period": validated["period"],
        "customer_name": validated["customer_name"],
        "report_type": validated.get("report_type") or "sbr",
        "requested_by": requested_by,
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
