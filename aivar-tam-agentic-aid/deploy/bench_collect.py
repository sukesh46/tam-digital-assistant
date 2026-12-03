#!/usr/bin/env python3
"""Collect scheduler benchmark harness (Phase 3).

Dry-run (CI-safe): synthetic latencies, no AWS calls.
Live mode: prints the plan and requires --i-confirm-live.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.pipeline.execution.scheduler import (  # noqa: E402
    WorkItem,
    WorkResult,
    run_scheduler,
    shard_tasks,
)


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil(p / 100.0 * len(ordered)) - 1)))
    return ordered[idx]


def dry_run(*, accounts: int, global_workers: int, per_account: int) -> dict:
    """Stubbed tasks with synthetic latencies (CE slower than inventory)."""
    latencies_ms = {
        "cost": 80,
        "commitments": 60,
        "optimization": 40,
        "support": 30,
        "inventory": 50,
        "security": 25,
        "trusted_advisor": 35,
        "cross_account": 45,
    }
    items: list[WorkItem] = []
    for i in range(accounts):
        aid = f"{100000000000 + i}"
        for source in latencies_ms:
            items.append(
                WorkItem(task_id=f"{aid}:{source}", source=source, account_id=aid)
            )

    def run(item: WorkItem) -> WorkResult:
        time.sleep(latencies_ms[item.source] / 1000.0)
        # Estimate one CE page per cost/commitments call for cost model.
        pages = 1 if item.source in {"cost", "commitments"} else 0
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=latencies_ms[item.source],
            calls=1,
            pages=pages,
        )

    t0 = time.monotonic()
    results = run_scheduler(
        items,
        run,
        global_workers=global_workers,
        per_account=per_account,
        service_limits={"cost": 2, "commitments": 2, "support": 2},
        deadline_seconds=600,
    )
    wall_s = time.monotonic() - t0
    by_account: dict[str, list[float]] = {}
    for r in results:
        by_account.setdefault(r.account_id, []).append(r.duration_ms)
    account_walls = [max(v) for v in by_account.values()]
    ce_pages = sum(r.pages for r in results)
    report = {
        "mode": "dry-run",
        "accounts": accounts,
        "tasks": len(results),
        "wall_seconds": round(wall_s, 3),
        "per_task_ms_p50": round(_percentile([r.duration_ms for r in results], 50), 1),
        "per_task_ms_p95": round(_percentile([r.duration_ms for r in results], 95), 1),
        "per_account_ms_p50": round(_percentile(account_walls, 50), 1),
        "per_account_ms_p95": round(_percentile(account_walls, 95), 1),
        "throttle_count": sum(r.throttles for r in results),
        "estimated_ce_cost_usd": round(ce_pages * 0.01, 4),
        "estimated_session_seconds": round(wall_s * math.ceil(accounts / 1), 3),
        "shards": len(shard_tasks(list(by_account), per_shard=1)),
        "mean_account_ms": round(statistics.mean(account_walls), 1) if account_walls else 0,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Synthetic latencies only")
    parser.add_argument("--accounts", type=int, default=10)
    parser.add_argument("--global-workers", type=int, default=6)
    parser.add_argument("--per-account", type=int, default=4)
    parser.add_argument(
        "--i-confirm-live",
        action="store_true",
        help="Required together with live mode (not implemented for CI)",
    )
    parser.add_argument("--live", action="store_true", help="Live AWS collect (gated)")
    args = parser.parse_args(argv)

    if args.live:
        print(
            "Live bench would assume read-only roles and call Cost Explorer "
            f"for {args.accounts} accounts. Estimated CE cost ~"
            f"${args.accounts * 3 * 0.01:.2f} (3 CE calls × $0.01).",
            file=sys.stderr,
        )
        if not args.i_confirm_live:
            print("Refusing: pass --i-confirm-live to run live mode.", file=sys.stderr)
            return 2
        print("Live mode is intentionally not implemented in CI; use --dry-run.", file=sys.stderr)
        return 3

    if not args.dry_run:
        print("Specify --dry-run (or gated --live).", file=sys.stderr)
        return 2

    report = dry_run(
        accounts=args.accounts,
        global_workers=args.global_workers,
        per_account=args.per_account,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
