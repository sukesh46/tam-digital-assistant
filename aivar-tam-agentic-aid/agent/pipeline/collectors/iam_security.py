"""IAM security posture collector (per account)."""

from __future__ import annotations

import csv
import io
import time
from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded
from config.settings import load_settings

ClientFactory = Callable[[str], Any]
SleepFn = Callable[[float], None]


def collect_security(
    *,
    client_factory: ClientFactory,
    account_ids: list[str],
    sleep_fn: SleepFn | None = None,
    deadline_seconds: float | None = None,
) -> Result:
    settings = load_settings()
    sleep = sleep_fn or time.sleep
    deadline = (
        deadline_seconds
        if deadline_seconds is not None
        else float(settings.IAM_REPORT_DEADLINE_SECONDS)
    )
    per_account: dict[str, str] = {}
    rows: list[list[str]] = []
    users: list[dict[str, Any]] = []
    report_pending: list[str] = []

    for account_id in account_ids:
        def _run(aid: str = account_id) -> dict[str, Any]:
            iam = client_factory(aid)
            # Kick off report generation first (async), then other IAM work.
            try:
                iam.generate_credential_report()
            except ClientError:
                pass

            summary = iam.get_account_summary().get("SummaryMap") or {}
            password_policy = "present"
            try:
                iam.get_account_password_policy()
            except ClientError as exc:
                code = (exc.response or {}).get("Error", {}).get("Code")
                if code in {"NoSuchEntity", "NoSuchEntityException"}:
                    password_policy = "missing"
                else:
                    raise

            report_csv = ""
            # Exponential backoff up to deadline (injectable sleep for tests).
            delay = 0.05
            elapsed = 0.0
            while elapsed <= deadline:
                try:
                    resp = iam.get_credential_report()
                    content = resp.get("Content") or b""
                    if isinstance(content, bytes):
                        report_csv = content.decode("utf-8", errors="replace")
                    else:
                        report_csv = str(content)
                    break
                except ClientError as exc:
                    code = (exc.response or {}).get("Error", {}).get("Code")
                    if code in {"ReportInProgress", "CredentialReportNotReady"}:
                        sleep(delay)
                        elapsed += delay
                        delay = min(delay * 2, 5.0)
                        continue
                    raise

            root_mfa = str(summary.get("AccountMFAEnabled", "—"))
            root_keys = "unknown"
            parsed_users: list[dict[str, Any]] = []
            if report_csv:
                reader = csv.DictReader(io.StringIO(report_csv))
                for row in reader:
                    user_name = row.get("user") or ""
                    entry = {
                        "account_id": aid,
                        "user": user_name,
                        "mfa_active": row.get("mfa_active"),
                        "access_key_1_active": row.get("access_key_1_active"),
                        "access_key_1_last_rotated": row.get("access_key_1_last_rotated"),
                        "access_key_2_active": row.get("access_key_2_active"),
                        "access_key_2_last_rotated": row.get("access_key_2_last_rotated"),
                        "password_enabled": row.get("password_enabled"),
                        "password_last_used": row.get("password_last_used"),
                        # Docs: report lists only the first two keys per user.
                    }
                    parsed_users.append(entry)
                    if user_name == "<root_account>":
                        root_keys = str(row.get("access_key_1_active") or "—")

            return {
                "report_ready": bool(report_csv),
                "row": [
                    aid,
                    root_mfa,
                    root_keys,
                    password_policy,
                    str(summary.get("Users", "—")),
                ],
                "users": parsed_users,
            }

        result = guarded("security", reasons.SECURITY_HOW, _run)
        if result.status == "ok":
            per_account[account_id] = "ok"
            rows.append((result.data or {}).get("row") or [account_id])
            if not (result.data or {}).get("report_ready", True):
                # Deadline passed before AWS finished generating the report.
                report_pending.append(account_id)
            users.extend((result.data or {}).get("users") or [])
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
                "rows": rows,
                "users": users,
                "report_pending_accounts": report_pending,
                "per_account_status": per_account,
            },
            per_account=per_account,
        )
    if all(v == "not_enabled" for v in per_account.values()):
        return Result(
            status="insufficient",
            reason=reasons.SECURITY,
            how_to_enable=reasons.SECURITY_HOW,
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
