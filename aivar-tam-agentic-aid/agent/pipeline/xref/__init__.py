"""Deterministic cross-account reference detection (no LLM, no bulk ingest)."""

from agent.pipeline.xref.classify import Classification, classify_reference
from agent.pipeline.xref.extract import (
    accounts_in_arn,
    extract_from_named_fields,
    extract_from_policy,
)
from agent.pipeline.xref.records import EvidencePtr, XRef

__all__ = [
    "Classification",
    "EvidencePtr",
    "XRef",
    "accounts_in_arn",
    "classify_reference",
    "extract_from_named_fields",
    "extract_from_policy",
]
