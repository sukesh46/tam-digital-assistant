"""AgentCore Runtime entrypoint — full job or collect worker microVM."""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

try:
    from bedrock_agentcore.runtime import BedrockAgentCoreApp
except ImportError:  # package layout varies by version
    from bedrock_agentcore import BedrockAgentCoreApp

from agent.pipeline.execution.worker import run_collect_worker
from agent.pipeline.orchestrator import run as run_pipeline
from agent.pipeline.progress import Progress

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("agent.app")

app = BedrockAgentCoreApp()
_job_locks: dict[str, threading.Lock] = {}
_job_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _job_locks_guard:
        if key not in _job_locks:
            _job_locks[key] = threading.Lock()
        return _job_locks[key]


def _parse_payload(payload: Any) -> dict[str, Any]:
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8")
    if isinstance(payload, str):
        return json.loads(payload)
    if isinstance(payload, dict):
        if "job_id" in payload or "kind" in payload:
            return payload
        inner = payload.get("payload") or payload.get("input") or payload
        if isinstance(inner, (bytes, bytearray, str)):
            return _parse_payload(inner)
        if isinstance(inner, dict):
            return inner
    raise ValueError("unrecognised payload")


@app.entrypoint
def entrypoint(payload: Any):
    data = _parse_payload(payload)
    kind = str(data.get("kind") or "job")
    job_id = str(data.get("job_id") or "")
    if not job_id:
        return {"accepted": False, "error": "missing job_id"}

    # Collect workers are one microVM per account; do not share the job lock.
    if kind in {"collect_account", "collect_payer"}:
        lock_key = f"worker:{job_id}:{data.get('account_id')}"
    else:
        lock_key = f"job:{job_id}"

    lock = _lock_for(lock_key)
    if not lock.acquire(blocking=False):
        return {"accepted": False, "error": "already running", "job_id": job_id}

    task_name = "collect_worker" if kind.startswith("collect_") else "qbr_pipeline"
    task_id = app.add_async_task(task_name)

    def worker() -> None:
        try:
            if kind in {"collect_account", "collect_payer"}:
                run_collect_worker(data)
            else:
                run_pipeline(data)
        except Exception:  # noqa: BLE001
            log.exception("unhandled pipeline error job_id=%s kind=%s", job_id, kind)
            if not kind.startswith("collect_"):
                try:
                    Progress(job_id).fail("Review failed; please retry")
                except Exception:  # noqa: BLE001
                    log.exception("could not mark job failed")
        finally:
            try:
                app.complete_async_task(task_id)
            finally:
                lock.release()

    threading.Thread(target=worker, daemon=True, name=f"aivar-{job_id[:8]}").start()
    return {"accepted": True, "job_id": job_id, "kind": kind}


if __name__ == "__main__":
    app.run()
