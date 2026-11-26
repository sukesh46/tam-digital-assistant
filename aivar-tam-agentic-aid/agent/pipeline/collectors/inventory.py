"""Inventory collector (per account × region). Bounded fan-out."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.base import Result, guarded

SessionFactory = Callable[[str], Any]  # account_id -> boto3 Session


def collect_inventory(
    *,
    session_factory: SessionFactory,
    account_ids: list[str],
    home_region: str,
    max_workers: int = 6,
    max_regions: int = 4,
) -> Result:
    per_account: dict[str, str] = {}
    ec2_rows: list[list[str]] = []
    data_rows: list[list[str]] = []

    def _for_account(account_id: str) -> tuple[str, str, list[list[str]], list[list[str]]]:
        def _run() -> dict[str, Any]:
            session = session_factory(account_id)
            ec2_global = session.client("ec2", region_name=home_region)
            regions_resp = ec2_global.describe_regions(AllRegions=False)
            region_names = [
                r["RegionName"]
                for r in regions_resp.get("Regions") or []
                if r.get("OptInStatus") in (None, "opt-in-not-required", "opted-in")
            ][:max_regions] or [home_region]

            local_ec2: list[list[str]] = []
            local_data: list[list[str]] = []

            def _region_work(region: str) -> tuple[list[list[str]], list[list[str]]]:
                rows_e: list[list[str]] = []
                rows_d: list[list[str]] = []
                try:
                    ec2 = session.client("ec2", region_name=region)
                    rds = session.client("rds", region_name=region)
                    eks = session.client("eks", region_name=region)
                    cache = session.client("elasticache", region_name=region)
                    reservations = ec2.describe_instances().get("Reservations") or []
                    for res in reservations:
                        for inst in res.get("Instances") or []:
                            rows_e.append(
                                [
                                    account_id,
                                    region,
                                    str(inst.get("InstanceId") or ""),
                                    str(inst.get("InstanceType") or ""),
                                    str(inst.get("State", {}).get("Name") or ""),
                                ]
                            )
                    for db in rds.describe_db_instances().get("DBInstances") or []:
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "RDS",
                                str(db.get("DBInstanceIdentifier") or ""),
                                str(db.get("DBInstanceClass") or ""),
                            ]
                        )
                    for cluster in rds.describe_db_clusters().get("DBClusters") or []:
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "RDS-Aurora",
                                str(cluster.get("DBClusterIdentifier") or ""),
                                str(cluster.get("Engine") or ""),
                            ]
                        )
                    for name in eks.list_clusters().get("clusters") or []:
                        desc = eks.describe_cluster(name=name).get("cluster") or {}
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "EKS",
                                name,
                                str(desc.get("version") or ""),
                            ]
                        )
                    for c in cache.describe_cache_clusters().get("CacheClusters") or []:
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "ElastiCache",
                                str(c.get("CacheClusterId") or ""),
                                str(c.get("CacheNodeType") or ""),
                            ]
                        )
                except ClientError as exc:
                    code = (exc.response or {}).get("Error", {}).get("Code")
                    if code in {"OptInRequired", "AuthFailure", "UnauthorizedOperation"}:
                        return rows_e, rows_d
                    raise
                return rows_e, rows_d

            with ThreadPoolExecutor(max_workers=min(max_regions, 4)) as pool:
                futs = [pool.submit(_region_work, r) for r in region_names]
                for fut in as_completed(futs):
                    e, d = fut.result()
                    local_ec2.extend(e)
                    local_data.extend(d)
            return {"ec2": local_ec2, "data": local_data}

        result = guarded("inventory", reasons.INVENTORY_HOW, _run)
        if result.status == "ok":
            return (
                account_id,
                "ok",
                list((result.data or {}).get("ec2") or []),
                list((result.data or {}).get("data") or []),
            )
        if result.status == "insufficient":
            return account_id, "not_enabled", [], []
        if result.status == "denied":
            return account_id, "denied", [], []
        return account_id, "error", [], []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_for_account, a) for a in account_ids]
        for fut in as_completed(futs):
            aid, status, e, d = fut.result()
            per_account[aid] = status
            ec2_rows.extend(e)
            data_rows.extend(d)

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={
                "ec2_rows": ec2_rows[:12],
                "data_rows": data_rows[:12],
                "per_account_status": per_account,
            },
            per_account=per_account,
        )
    if all(v == "not_enabled" for v in per_account.values()):
        return Result(
            status="insufficient",
            reason=reasons.INVENTORY,
            how_to_enable=reasons.INVENTORY_HOW,
            per_account=per_account,
        )
    if all(v == "denied" for v in per_account.values()):
        return Result(
            status="denied",
            reason=reasons.DENIED,
            how_to_enable=reasons.DENIED_HOW,
            per_account=per_account,
        )
    return Result(
        status="error",
        reason=reasons.ERROR,
        how_to_enable=reasons.ERROR_HOW,
        per_account=per_account,
    )
