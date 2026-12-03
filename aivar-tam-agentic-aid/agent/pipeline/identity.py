"""Mode 1 live identity checks — layers (c) and (d) (v2 §8.4).

Callable from the Runtime after AssumeRole. Unit-tested with mocks; the owner's
standalone account cannot live-exercise Mode 1.
"""

from __future__ import annotations

from typing import Any, Protocol

from botocore.exceptions import ClientError


class IdentityValidationError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        offending_ids: list[str] | None = None,
        suggested_management_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.offending_ids = offending_ids or []
        self.suggested_management_id = suggested_management_id


class _STS(Protocol):
    def get_caller_identity(self) -> dict[str, Any]: ...


class _Orgs(Protocol):
    def describe_organization(self) -> dict[str, Any]: ...

    def get_paginator(self, name: str) -> Any: ...


def validate_management_account(
    *,
    management_id: str,
    member_ids: list[str],
    sts_client: _STS,
    organizations_client: _Orgs,
) -> dict[str, Any]:
    """Layers (c)+(d). Never logs MasterAccountEmail or account emails (PII)."""
    ident = sts_client.get_caller_identity()
    assumed_account = str(ident.get("Account") or "")
    if assumed_account != management_id:
        raise IdentityValidationError(
            f"Assumed role is in account {assumed_account}, not {management_id}.",
            code="assume_role_account_mismatch",
            offending_ids=[assumed_account, management_id],
        )

    try:
        org = organizations_client.describe_organization().get("Organization") or {}
    except ClientError as exc:
        err = (exc.response or {}).get("Error") or {}
        code = str(err.get("Code") or "")
        if code == "AWSOrganizationsNotInUseException":
            raise IdentityValidationError(
                f"Account {management_id} is not in an AWS Organization. "
                "Use Mode 2 (members only) for this customer.",
                code="not_an_organization",
                offending_ids=[management_id],
            ) from exc
        if code in {"AccessDeniedException", "AccessDenied"}:
            raise IdentityValidationError(
                "The read-only role cannot call organizations:DescribeOrganization. "
                "Add that permission to AivarTAM-ReadOnly-Review and retry.",
                code="organizations_access_denied",
                offending_ids=[management_id],
            ) from exc
        raise IdentityValidationError(
            "Could not describe the organization for the management account.",
            code="organizations_error",
            offending_ids=[management_id],
        ) from exc

    master = str(org.get("MasterAccountId") or "")
    # Do not surface MasterAccountEmail anywhere.
    if master != management_id:
        raise IdentityValidationError(
            f"Account {management_id} is a member account. "
            f"Its management account is {master}.",
            code="management_is_member",
            offending_ids=[management_id],
            suggested_management_id=master or None,
        )

    # Layer (d): every member must appear ACTIVE in ListAccounts.
    active: set[str] = set()
    statuses: dict[str, str] = {}
    try:
        paginator = organizations_client.get_paginator("list_accounts")
        for page in paginator.paginate():
            for acct in page.get("Accounts") or []:
                aid = str(acct.get("Id") or "")
                st = str(acct.get("Status") or "")
                if aid:
                    statuses[aid] = st
                    if st == "ACTIVE":
                        active.add(aid)
    except ClientError as exc:
        err = (exc.response or {}).get("Error") or {}
        code = str(err.get("Code") or "")
        if code in {"AccessDeniedException", "AccessDenied"}:
            raise IdentityValidationError(
                "The read-only role cannot call organizations:ListAccounts. "
                "This action is only available from the management account role.",
                code="list_accounts_access_denied",
                offending_ids=[management_id],
            ) from exc
        raise IdentityValidationError(
            "Could not list organization accounts.",
            code="list_accounts_error",
            offending_ids=[management_id],
        ) from exc

    offending = [
        mid for mid in member_ids if mid not in active
    ]
    if offending:
        detail = []
        for mid in offending:
            st = statuses.get(mid)
            if st is None:
                detail.append(f"{mid} (not in organization)")
            else:
                detail.append(f"{mid} (status={st})")
        raise IdentityValidationError(
            "Some member accounts are missing or not ACTIVE in the organization: "
            + "; ".join(detail),
            code="members_not_in_organization",
            offending_ids=offending,
        )

    return {
        "ok": True,
        "master_account_id": master,
        "member_count": len(member_ids),
        # Every account in the organisation (any status): the one ListAccounts per
        # job, reused by cross-account classification instead of N per-account calls.
        "org_account_ids": sorted(statuses),
    }
