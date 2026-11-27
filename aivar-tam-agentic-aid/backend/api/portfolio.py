"""Caller / portfolio seam (Cognito later). v2: customers with management + members."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import boto3

from config.settings import load_settings


@dataclass(frozen=True)
class CustomerRef:
    customer_id: str
    customer_name: str
    management_id: str | None
    member_account_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Caller:
    tam_id: str
    customers: list[CustomerRef]

    @property
    def account_ids(self) -> list[str]:
        """Flat union of member IDs (and management IDs) for legacy callers."""
        out: list[str] = []
        seen: set[str] = set()
        for c in self.customers:
            if c.management_id and c.management_id not in seen:
                out.append(c.management_id)
                seen.add(c.management_id)
            for a in c.member_account_ids:
                if a not in seen:
                    out.append(a)
                    seen.add(a)
        return out


def _customer_from_item(item: dict[str, Any]) -> CustomerRef:
    mgmt = item.get("management_id")
    mgmt_s = str(mgmt) if mgmt else None
    members = item.get("member_account_ids") or item.get("account_ids") or []
    if isinstance(members, set):
        members = sorted(members)
    return CustomerRef(
        customer_id=str(item.get("customer_id") or item.get("tam_id") or "default"),
        customer_name=str(item.get("customer_name") or "Customer"),
        management_id=mgmt_s,
        member_account_ids=[str(a) for a in members],
    )


def get_caller(event: dict[str, Any] | None = None) -> Caller:
    """Now: fixed DEFAULT_TAM_ID + portfolios table. Later: Cognito JWT claims."""
    settings = load_settings()
    tam_id = settings.DEFAULT_TAM_ID
    # --- Cognito seam (later) ---
    # claims = (event or {}).get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims")
    # if claims: tam_id = claims["sub"]
    table = settings.PORTFOLIOS_TABLE
    if not table:
        return Caller(tam_id=tam_id, customers=[])

    ddb = boto3.resource("dynamodb", region_name=settings.AWS_REGION)
    tbl = ddb.Table(table)

    # v2: query by tam_id (PK) with customer_id SK. v1 legacy: single item PK=tam_id.
    customers: list[CustomerRef] = []
    try:
        resp = tbl.query(
            KeyConditionExpression="tam_id = :t",
            ExpressionAttributeValues={":t": tam_id},
        )
        items = list(resp.get("Items") or [])
    except Exception:  # noqa: BLE001 — table may still be legacy shape
        items = []

    if not items:
        item = tbl.get_item(Key={"tam_id": tam_id}).get("Item")
        if item:
            # Legacy flat row → one synthetic customer
            accounts = [str(a) for a in (item.get("account_ids") or [])]
            customers.append(
                CustomerRef(
                    customer_id=str(item.get("customer_id") or "cust-default"),
                    customer_name=str(item.get("customer_name") or "Customer"),
                    management_id=(
                        str(item["management_id"]) if item.get("management_id") else None
                    ),
                    member_account_ids=accounts,
                )
            )
    else:
        for item in items:
            customers.append(_customer_from_item(item))

    return Caller(tam_id=tam_id, customers=customers)


def portfolio_response(caller: Caller) -> dict[str, Any]:
    return {
        "tam_id": caller.tam_id,
        "customers": [
            {
                "customer_id": c.customer_id,
                "customer_name": c.customer_name,
                "management_id": c.management_id,
                "member_account_ids": list(c.member_account_ids),
            }
            for c in caller.customers
        ],
    }
