"""IAM security posture collector (per account)."""

from __future__ import annotations

import csv
import io
import time
from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded

ClientFactory = Callable[[str], Any]


def collect_security(
    *,
    client_factory: ClientFactory,
    account_ids: list[str],
    poll_attempts: int = 8,
) -> Result:
    per_account: dict[str, str] = {}
    rows: list[list[str]] = []

    for account_id in account_ids:
        def _run(aid: str = account_id) -> dict[str, Any]:
            iam = client_factory(aid)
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
            # Credential report
            try:
                iam.generate_credential_report()
            except ClientError:
                pass
            report_csv = ""
            for _ in range(poll_attempts):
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
                        time.sleep(0.05)
                        continue
                    raise
            root_mfa = str(summary.get("AccountMFAEnabled", "—"))
            root_keys = "unknown"
            if report_csv:
                reader = csv.DictReader(io.StringIO(report_csv))
                for row in reader:
                    if row.get("user") == "<root_account>":
                        root_keys = str(row.get("access_key_1_active") or "—")
                        break
            return {
                "row": [
                    aid,
                    root_mfa,
                    root_keys,
                    password_policy,
                    str(summary.get("Users", "—")),
                ]
            }

        result = guarded("security", reasons.SECURITY_HOW, _run)
        if result.status == "ok":
            per_account[account_id] = "ok"
            rows.append((result.data or {}).get("row") or [account_id])
        elif result.status == "insufficient":
            per_account[account_id] = "not_enabled"
        elif result.status == "denied":
            per_account[account_id] = "denied"
        else:
            per_account[account_id] = "error"

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={"rows": rows[:12], "per_account_status": per_account},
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
