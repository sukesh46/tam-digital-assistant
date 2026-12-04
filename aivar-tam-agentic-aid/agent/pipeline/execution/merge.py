"""Merge per-account / payer envelopes into the slide_data raw shape."""

from __future__ import annotations

import json
import logging
from typing import Any

import boto3

from agent.pipeline.normalise.collation import merge_envelopes_in_memory
from config.settings import load_settings

log = logging.getLogger(__name__)


def _get_json(bucket: str, key: str, region: str) -> dict[str, Any]:
    s3 = boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
    )
    obj = s3.get_object(Bucket=bucket, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))


def load_envelope(job_id: str, account_key: str) -> dict[str, Any]:
    settings = load_settings()
    key = f"jobs/{job_id}/raw/{account_key}/envelope.json"
    return _get_json(settings.OUTPUT_BUCKET, key, settings.AWS_REGION)


def merge_envelopes(
    *,
    job_id: str,
    member_ids: list[str],
    management_id: str | None,
    sources: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Build the collector raw dict expected by build_slide_data.

    Mode 1: payer owns cost/commitments/optimization; members own the rest.
    Mode 2: every member owns all sources; additive metrics sum, ratios do not.
    """
    payer = None
    if management_id:
        try:
            payer = load_envelope(job_id, "payer")
        except Exception as exc:  # noqa: BLE001
            log.warning("payer envelope not loaded job=%s err=%s", job_id, type(exc).__name__)
            payer = None

    members: list[dict[str, Any]] = []
    for aid in member_ids:
        try:
            members.append(load_envelope(job_id, aid))
        except Exception as exc:  # noqa: BLE001
            # Never silent: the member is kept (as an explicit per-account error in
            # the merged sources) and the failure class is logged without payloads.
            log.warning(
                "member envelope not loaded job=%s account=%s err=%s",
                job_id,
                aid,
                type(exc).__name__,
            )
            members.append(
                {
                    "kind": "collect_account",
                    "account_id": aid,
                    "sources": {},
                    "load_error": type(exc).__name__,
                }
            )

    return merge_envelopes_in_memory(members=members, payer=payer, sources=sources)
