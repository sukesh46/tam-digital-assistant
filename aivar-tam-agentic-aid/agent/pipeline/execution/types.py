"""Shared types for collector execution backends."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal


TaskKind = Literal["collect_account", "collect_payer"]


@dataclass(frozen=True)
class Task:
    kind: TaskKind
    account_id: str  # member id, or management id for payer
    member_ids: tuple[str, ...] = ()
    label: str = ""
    # Everything a worker needs without re-deriving it per account:
    selected_ids: tuple[str, ...] = ()  # all accounts the user selected (in-scope set)
    org_account_ids: tuple[str, ...] | None = None  # ListAccounts once per job; None = unknown
    external_id_param: str | None = None
    requested_by: str | None = None
    # Sources this unit must not collect (payer-scoped ones when a payer task covers them).
    skip_sources: tuple[str, ...] = ()

    def to_payload(self) -> dict[str, Any]:
        """JSON-safe form carried through Step Functions to the worker."""
        return {
            "kind": self.kind,
            "account_id": self.account_id,
            "member_ids": list(self.member_ids),
            "label": self.label,
            "selected_ids": list(self.selected_ids),
            "org_account_ids": (
                None if self.org_account_ids is None else list(self.org_account_ids)
            ),
            "external_id_param": self.external_id_param or "",
            "requested_by": self.requested_by or "",
            "skip_sources": list(self.skip_sources),
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "Task":
        kind = str(payload.get("kind") or "collect_account")
        org = payload.get("org_account_ids")
        return cls(
            kind=kind if kind in {"collect_account", "collect_payer"} else "collect_account",  # type: ignore[arg-type]
            account_id=str(payload.get("account_id") or ""),
            member_ids=tuple(str(a) for a in (payload.get("member_ids") or [])),
            label=str(payload.get("label") or ""),
            selected_ids=tuple(str(a) for a in (payload.get("selected_ids") or [])),
            org_account_ids=None if org is None else tuple(str(a) for a in org),
            external_id_param=(str(payload["external_id_param"]) or None)
            if payload.get("external_id_param")
            else None,
            requested_by=(str(payload["requested_by"]) or None)
            if payload.get("requested_by")
            else None,
            skip_sources=tuple(str(s) for s in (payload.get("skip_sources") or [])),
        )


@dataclass
class TaskResult:
    task_id: str
    kind: TaskKind
    account_id: str
    status: Literal["ok", "partial", "failed", "error", "timed_out"] = "ok"
    summary: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    duration_ms: int = 0
    s3_prefix: str = ""


TaskFn = Callable[[Task], TaskResult]
