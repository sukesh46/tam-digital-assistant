"""Caller / portfolio seam (Cognito later)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import boto3

from config.settings import load_settings


@dataclass(frozen=True)
class Caller:
    tam_id: str
    account_ids: list[str]


def get_caller(event: dict[str, Any] | None = None) -> Caller:
    """Now: fixed DEFAULT_TAM_ID + portfolios table. Later: Cognito JWT claims."""
    settings = load_settings()
    tam_id = settings.DEFAULT_TAM_ID
    # --- Cognito seam (later) ---
    # claims = (event or {}).get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims")
    # if claims: tam_id = claims["sub"]
    table = settings.PORTFOLIOS_TABLE
    if not table:
        return Caller(tam_id=tam_id, account_ids=[])
    ddb = boto3.resource("dynamodb", region_name=settings.AWS_REGION)
    item = ddb.Table(table).get_item(Key={"tam_id": tam_id}).get("Item") or {}
    accounts = list(item.get("account_ids") or [])
    return Caller(tam_id=tam_id, account_ids=[str(a) for a in accounts])
