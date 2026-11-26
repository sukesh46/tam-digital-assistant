"""Credential seam: one place that decides how we get credentials for an account.

TEST MODE (default): assume the read-only role in the same account (no ExternalId).
MEMBER MODE: uncomment ExternalId path; ExternalId must come from a server-side store.
"""

from __future__ import annotations

import logging
import time

import boto3

from config.settings import load_settings

log = logging.getLogger(__name__)

# account_id -> (session, expires_at_epoch)
_cache: dict[str, tuple[boto3.Session, float]] = {}

# Refresh 5 minutes before absolute expiry.
_REFRESH_MARGIN_SECONDS = 300
_SESSION_DURATION = 3600


def clear_cache() -> None:
    _cache.clear()


def _assume(
    role_arn: str,
    session_name: str,
    external_id: str | None = None,
    *,
    region: str,
) -> boto3.Session:
    sts = boto3.client("sts", region_name=region)
    kwargs: dict = {
        "RoleArn": role_arn,
        "RoleSessionName": session_name[:64],
        "DurationSeconds": _SESSION_DURATION,
    }
    if external_id:
        kwargs["ExternalId"] = external_id
    log.info(
        "action=assume_role account_role=%s session_name=%s external_id_set=%s",
        role_arn.split(":role/")[-1],
        session_name[:64],
        bool(external_id),
    )
    creds = sts.assume_role(**kwargs)["Credentials"]
    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=region,
    )


def get_session_for(account_id: str, tam_id: str) -> boto3.Session:
    """ONE place that decides how we get credentials for an account."""
    settings = load_settings()
    now = time.time()
    hit = _cache.get(account_id)
    # Valid while now < expires_at - margin
    if hit and now < (hit[1] - _REFRESH_MARGIN_SECONDS):
        return hit[0]

    session_name = f"tam-{tam_id}"
    role_arn = f"arn:aws:iam::{account_id}:role/{settings.READONLY_ROLE_NAME}"

    # ---- TEST MODE (same account): assume the read-only role, NO ExternalId ----
    sess = _assume(role_arn, session_name, region=settings.AWS_REGION)
    # ---- MEMBER MODE: un-comment, and remove the lines above ----
    # external_id = lookup_external_id(customer_id)  # server-side only, never user input
    # sess = _assume(role_arn, session_name, external_id, region=settings.AWS_REGION)

    _cache[account_id] = (sess, now + _SESSION_DURATION)
    return sess
