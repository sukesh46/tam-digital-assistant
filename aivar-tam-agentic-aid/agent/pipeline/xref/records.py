"""Compact cross-account reference records."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class EvidencePtr:
    """Pointer to raw evidence in S3 (key + JSON pointer)."""

    s3_key: str
    json_pointer: str

    def to_dict(self) -> dict[str, str]:
        return {"s3_key": self.s3_key, "json_pointer": self.json_pointer}


@dataclass(frozen=True)
class XRef:
    """One directed cross-account reference.

    A reference is metadata, never permission — detecting a link must never
    trigger additional privileged client calls.
    """

    src_account: str
    src_resource: str
    dst_account: str
    via: str
    kind: str
    evidence_ptr: EvidencePtr

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["evidence_ptr"] = self.evidence_ptr.to_dict()
        return d
