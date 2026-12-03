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
