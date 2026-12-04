"""Job progress writer (DynamoDB) with fixed UI step labels."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError

from config.settings import load_settings

log = logging.getLogger(__name__)

State = Literal["pending", "running", "done", "warn", "failed"]


@dataclass(frozen=True)
class StepDef:
    key: str
    label: str
    weight: int


# Weights: assume 5, collect 40 (split across 4 collect steps), normalise 10, build 35, publish 10
STEP_DEFS: tuple[StepDef, ...] = (
    StepDef("assume_roles", "Checking access and account setup", 5),
    StepDef("collect_cost", "Collecting cost and commitments", 10),
    StepDef("collect_opt_ta", "Collecting optimization and Trusted Advisor", 10),
    StepDef("collect_support", "Collecting support cases", 10),
    StepDef("collect_inv_sec", "Collecting inventory and security posture", 10),
    StepDef("normalise", "Normalising data and computing facts", 10),
    StepDef("build", "Writing the deck", 35),
    StepDef("publish", "Publishing your file", 10),
)


def percent_for(step_key: str, state: State) -> int:
    total = 0
    for step in STEP_DEFS:
        if step.key == step_key:
            if state == "done":
                total += step.weight
            return total
        total += step.weight
    return min(total, 100)


class Progress:
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id
        settings = load_settings()
        self._table = boto3.resource("dynamodb", region_name=settings.AWS_REGION).Table(
            settings.JOBS_TABLE
        )
        self._steps: list[dict[str, Any]] = [
            {"key": s.key, "label": s.label, "state": "pending", "detail": ""} for s in STEP_DEFS
        ]
        self._events: list[dict[str, Any]] = []
        self._account_status: dict[str, str] = {}

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _flush(self, **extra: Any) -> None:
        # `percent`, `status`, `error` are DynamoDB reserved words — always alias.
        expr = (
            "SET heartbeat_at = :h, steps = :steps, #events = :events, #percent = :p"
        )
        values: dict[str, Any] = {
            ":h": self._now(),
            ":steps": self._steps,
            ":events": self._events[-100:],
            ":p": int(extra.get("percent", 0)),
        }
        names: dict[str, str] = {
            "#percent": "percent",
            "#events": "events",
        }
        if "status" in extra:
            expr += ", #s = :s"
            values[":s"] = extra["status"]
            names["#s"] = "status"
        if "stage" in extra:
            expr += ", #stage = :stage"
            values[":stage"] = extra["stage"]
            names["#stage"] = "stage"
        if "sources" in extra:
            expr += ", #sources = :sources"
            values[":sources"] = extra["sources"]
            names["#sources"] = "sources"
        if "result" in extra:
            expr += ", #r = :r"
            values[":r"] = extra["result"]
            names["#r"] = "result"
        if "error" in extra:
            expr += ", #e = :e"
            values[":e"] = extra["error"]
            names["#e"] = "error"
        if "account_status" in extra:
            expr += ", account_status = :as"
            values[":as"] = extra["account_status"]
        self._table.update_item(
            Key={"job_id": self.job_id},
            UpdateExpression=expr,
            ExpressionAttributeValues=values,
            ExpressionAttributeNames=names,
        )

    def heartbeat(self) -> None:
        """Touch heartbeat_at without changing step state (SFN poll loop)."""
        self._flush(percent=self._current_percent())

    def begin_accounts(self, total: int) -> None:
        """Initialise the per-account counters (also repairs legacy job rows)."""
        self._table.update_item(
            Key={"job_id": self.job_id},
            UpdateExpression=(
                "SET accounts_total = :n, "
                "accounts_done = if_not_exists(accounts_done, :zero), "
                "account_status = if_not_exists(account_status, :empty)"
            ),
            ExpressionAttributeValues={":n": int(total), ":zero": 0, ":empty": {}},
        )

    def begin_sources(self, totals: dict[str, int]) -> None:
        """Declare how many units each source needs (members, or 1 for the payer)."""
        self._table.update_item(
            Key={"job_id": self.job_id},
            UpdateExpression="SET source_totals = :t, source_progress = :p",
            ExpressionAttributeValues={
                ":t": {k: int(v) for k, v in totals.items()},
                ":p": {k: {} for k in totals},
            },
        )

    def source_done(
        self, source: str, unit_key: str, status: str, *, overwrite: bool = True
    ) -> None:
        """Record one unit's final status for one source (idempotent overwrite).

        The UI computes a bar as len(source_progress[source]) / source_totals[source],
        so concurrent workers and retried sources can never over- or under-count."""
        condition = "attribute_exists(source_progress.#s)"
        if not overwrite:
            condition += " AND attribute_not_exists(source_progress.#s.#u)"
        try:
            self._table.update_item(
                Key={"job_id": self.job_id},
                UpdateExpression="SET source_progress.#s.#u = :v, heartbeat_at = :h",
                ConditionExpression=condition,
                ExpressionAttributeNames={"#s": source, "#u": unit_key},
                ExpressionAttributeValues={":v": status, ":h": self._now()},
            )
        except ClientError as exc:
            if (exc.response or {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return  # unknown source, or a worker already reported this unit
            raise

    def account_done(self, account_id: str, status: str) -> None:
        """Count one finished account: atomic, idempotent, never clobbers other accounts.

        Workers in separate microVMs each call this for their own account, so the
        per-account status is written at a nested path (not as a whole map) and the
        counter only moves the first time an account reports.
        """
        self._account_status[account_id] = status
        names = {"#a": account_id}
        values = {":s": status, ":h": self._now(), ":one": 1}
        update = "SET account_status.#a = :s, heartbeat_at = :h ADD accounts_done :one"
        condition = "attribute_not_exists(account_status.#a)"

        def _write() -> None:
            self._table.update_item(
                Key={"job_id": self.job_id},
                UpdateExpression=update,
                ConditionExpression=condition,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )

        try:
            _write()
        except ClientError as exc:
            code = (exc.response or {}).get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException":
                return  # this account was already counted
            if code != "ValidationException":
                raise
            # Legacy row without the status map: create it, then retry once.
            self._table.update_item(
                Key={"job_id": self.job_id},
                UpdateExpression=(
                    "SET account_status = if_not_exists(account_status, :empty), "
                    "accounts_done = if_not_exists(accounts_done, :zero)"
                ),
                ExpressionAttributeValues={":empty": {}, ":zero": 0},
            )
            try:
                _write()
            except ClientError as exc2:
                if (exc2.response or {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise

    def event(self, level: str, msg: str) -> None:
        self._events.append({"t": self._now(), "level": level, "msg": msg[:300]})
        self._flush(percent=self._current_percent())

    def _current_percent(self) -> int:
        pct = 0
        for step, spec in zip(self._steps, STEP_DEFS):
            if step["state"] == "done":
                pct += spec.weight
            elif step["state"] == "running":
                break
            else:
                break
        # include completed fully
        pct = 0
        for step, spec in zip(self._steps, STEP_DEFS):
            if step["state"] == "done":
                pct += spec.weight
        return min(pct, 100)

    def step(self, key: str) -> "_StepHandle":
        return _StepHandle(self, key)

    def set_running(self) -> None:
        self._flush(status="running", stage="assume_roles", percent=0)

    def set_sources(self, sources: dict[str, Any]) -> None:
        self._flush(sources=sources, percent=self._current_percent())

    def succeed(self, result: dict[str, Any]) -> None:
        for s in self._steps:
            if s["state"] in {"pending", "running"}:
                s["state"] = "done"
        self._flush(status="succeeded", stage="done", percent=100, result=result)

    def fail(self, message: str) -> None:
        for s in self._steps:
            if s["state"] == "running":
                s["state"] = "failed"
        self._flush(status="failed", percent=self._current_percent(), error=message[:500])


class _StepHandle:
    def __init__(self, progress: Progress, key: str) -> None:
        self.progress = progress
        self.key = key

    def _find(self) -> dict[str, Any]:
        for s in self.progress._steps:
            if s["key"] == self.key:
                return s
        raise KeyError(self.key)

    def start(self, detail: str = "") -> None:
        row = self._find()
        row["state"] = "running"
        row["detail"] = detail
        self.progress._flush(stage=self.key, percent=self.progress._current_percent())

    def done(self, detail: str = "") -> None:
        row = self._find()
        row["state"] = "done"
        row["detail"] = detail
        self.progress._flush(stage=self.key, percent=self.progress._current_percent())

    def warn(self, detail: str = "") -> None:
        row = self._find()
        row["state"] = "warn"
        row["detail"] = detail
        self.progress._flush(percent=self.progress._current_percent())

    def fail(self, detail: str = "") -> None:
        row = self._find()
        row["state"] = "failed"
        row["detail"] = detail
        self.progress._flush(percent=self.progress._current_percent())
