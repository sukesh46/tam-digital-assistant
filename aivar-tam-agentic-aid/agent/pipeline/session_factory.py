"""Credential seam: one place that decides how we get credentials for an account.

TEST MODE (CROSS_ACCOUNT_MODE=off): assume the read-only role in-account (no ExternalId).
MEMBER MODE (CROSS_ACCOUNT_MODE=external_id): read ExternalId from SSM by parameter name
(server-side only) and pass it to AssumeRole.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import boto3

from config.settings import load_settings

log = logging.getLogger(__name__)

# account_id -> (session, expires_at_epoch)
_cache: dict[str, tuple[boto3.Session, float]] = {}
# external_id_param -> value (short TTL not required; clear_cache resets)
_external_id_cache: dict[str, str] = {}

# Refresh 5 minutes before absolute expiry.
_REFRESH_MARGIN_SECONDS = 300
_SESSION_DURATION = 3600


_lock = threading.RLock()


def clear_cache(account_id: str | None = None) -> None:
    """Drop cached sessions. With ``account_id`` only that account is invalidated,
    so concurrent collect units in threads mode do not wipe each other's sessions."""
    with _lock:
        if account_id is None:
            _cache.clear()
            _external_id_cache.clear()
        else:
            _cache.pop(account_id, None)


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


def lookup_external_id(
    param_name: str,
    *,
    region: str,
    ssm_client: Any | None = None,
) -> str:
    """Read ExternalId from SSM by parameter *name*. Never log the value."""
    if not param_name:
        raise RuntimeError("external_id_param is empty")
    with _lock:
        cached = _external_id_cache.get(param_name)
    if cached:
        return cached
    client = ssm_client or boto3.client("ssm", region_name=region)
    log.info("action=ssm_get_parameter name_suffix=%s", param_name[-24:])
    resp = client.get_parameter(Name=param_name, WithDecryption=True)
    value = str((resp.get("Parameter") or {}).get("Value") or "")
    if not value:
        raise RuntimeError(f"SSM parameter {param_name!r} is empty")
    with _lock:
        _external_id_cache[param_name] = value
    return value


def get_session_for(
    account_id: str,
    tam_id: str,
    *,
    external_id_param: str | None = None,
    requested_by: str | None = None,
) -> boto3.Session:
    """ONE place that decides how we get credentials for an account."""
    settings = load_settings()
    now = time.time()
    with _lock:
        hit = _cache.get(account_id)
    # Valid while now < expires_at - margin
    if hit and now < (hit[1] - _REFRESH_MARGIN_SECONDS):
        return hit[0]

    # CloudTrail-friendly session name; prefer requested_by audit field when set.
    who = (requested_by or tam_id or "user").strip() or "user"
    session_name = f"tam-{who}"
    role_arn = f"arn:aws:iam::{account_id}:role/{settings.READONLY_ROLE_NAME}"

    external_id: str | None = None
    if settings.CROSS_ACCOUNT_MODE == "external_id":
        # # TODO(input-needed): IAM for ssm:GetParameter + broader sts:AssumeRole
        # must be approved before enabling in shared environments (Phase 7 STOP).
        param = external_id_param or ""
        if not param:
            # Fall back to prefix + account when org metadata not passed.
            param = f"{settings.EXTERNAL_ID_PARAM_PREFIX.rstrip('/')}/{account_id}"
        external_id = lookup_external_id(param, region=settings.AWS_REGION)

    sess = _assume(
        role_arn, session_name, external_id=external_id, region=settings.AWS_REGION
    )

    with _lock:
        _cache[account_id] = (sess, now + _SESSION_DURATION)
    return sess
