"""Upload deck artefact to S3 and finalise job result."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import boto3

from config.settings import load_settings


def safe_filename(customer: str, period_label: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", customer).strip("_")[:40] or "customer"
    period = re.sub(r"[^A-Za-z0-9]+", "_", period_label).strip("_")[:30] or "period"
    return f"QBR_{slug}_{period}.pptx"


def publish_pptx(
    *,
    job_id: str,
    local_path: Path,
    customer_name: str,
    period_label: str,
    slide_count: int,
    insufficient_sections: list[str],
    build_mode: str,
    slide_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = load_settings()
    name = safe_filename(customer_name, period_label)
    key = f"jobs/{job_id}/{name}"
    s3 = boto3.client("s3", region_name=settings.AWS_REGION)
    s3.put_object(
        Bucket=settings.OUTPUT_BUCKET,
        Key=key,
        Body=local_path.read_bytes(),
        ServerSideEncryption="AES256",
        ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    if slide_data is not None:
        s3.put_object(
            Bucket=settings.OUTPUT_BUCKET,
            Key=f"jobs/{job_id}/slide_data.json",
            Body=json.dumps(slide_data, default=str).encode("utf-8"),
            ServerSideEncryption="AES256",
            ContentType="application/json",
        )
    return {
        "s3_key": key,
        "slide_count": slide_count,
        "insufficient_sections": insufficient_sections,
        "build_mode": build_mode,
    }
