"""Inventory collector (per account × region). Full region scan; no silent truncation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import contracts as C
from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import make_client, paginate
from agent.pipeline.collectors.base import Result, guarded
from agent.pipeline.collectors.regions import enabled_regions
from agent.pipeline.xref.extract import accounts_in_arn
from config.settings import load_settings

SessionFactory = Callable[[str], Any]  # account_id -> boto3 Session


def _arn_ref(
    *,
    src_resource: str,
    arn: str,
    via: str,
    json_pointer: str,
) -> dict[str, str] | None:
    found = accounts_in_arn(arn)
    if not found:
        return None
    return {
        "src_resource": src_resource,
        "dst_account": found[0],
        "via": via,
        "s3_key": "",
        "json_pointer": json_pointer,
        "arn": arn,
    }


def collect_inventory(
    *,
    session_factory: SessionFactory,
    account_ids: list[str],
    home_region: str,
    max_workers: int = 6,
    region_concurrency: int | None = None,
) -> Result:
    settings = load_settings()
    # PER_ACCOUNT_REGION_CAP is concurrency only — never a scope limit (D3).
    region_workers = region_concurrency or settings.PER_ACCOUNT_REGION_CAP
    per_account: dict[str, str] = {}
    ec2_rows: list[list[str]] = []
    data_rows: list[list[str]] = []
    arn_refs: list[dict[str, str]] = []
    any_truncated = False

    def _for_account(
        account_id: str,
    ) -> tuple[str, str, list[list[str]], list[list[str]], list[dict[str, str]], bool]:
        def _run() -> dict[str, Any]:
            session = session_factory(account_id)
            region_names = enabled_regions(session, home_region=home_region)
            local_ec2: list[list[str]] = []
            local_data: list[list[str]] = []
            local_arns: list[dict[str, str]] = []
            truncated = False

            def _region_work(
                region: str,
            ) -> tuple[list[list[str]], list[list[str]], list[dict[str, str]], bool]:
                rows_e: list[list[str]] = []
                rows_d: list[list[str]] = []
                refs: list[dict[str, str]] = []
                region_truncated = False
                try:
                    ec2 = make_client(session, "ec2", region_name=region)
                    rds = make_client(session, "rds", region_name=region)
                    eks = make_client(session, "eks", region_name=region)
                    cache = make_client(session, "elasticache", region_name=region)

                    ec2_page = paginate(
                        ec2,
                        "describe_instances",
                        result_key=C.EC2_INSTANCES_RESULT,
                    )
                    region_truncated = region_truncated or ec2_page.truncated
                    for ri, res in enumerate(ec2_page.items):
                        for ii, inst in enumerate(res.get("Instances") or []):
                            iid = str(inst.get("InstanceId") or "")
                            rows_e.append(
                                [
                                    account_id,
                                    region,
                                    iid,
                                    str(inst.get("InstanceType") or ""),
                                    str(inst.get("State", {}).get("Name") or ""),
                                ]
                            )
                            profile = inst.get("IamInstanceProfile") or {}
                            profile_arn = str(profile.get("Arn") or "")
                            ref = _arn_ref(
                                src_resource=iid or f"instance-{ri}-{ii}",
                                arn=profile_arn,
                                via="ec2_instance_profile",
                                json_pointer=(
                                    f"/Reservations/{ri}/Instances/{ii}"
                                    "/IamInstanceProfile/Arn"
                                ),
                            )
                            if ref:
                                refs.append(ref)

                    rds_page = paginate(
                        rds,
                        "describe_db_instances",
                        result_key=C.RDS_INSTANCES_RESULT,
                    )
                    region_truncated = region_truncated or rds_page.truncated
                    for di, db in enumerate(rds_page.items):
                        db_id = str(db.get("DBInstanceIdentifier") or "")
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "RDS",
                                db_id,
                                str(db.get("DBInstanceClass") or ""),
                            ]
                        )
                        ref = _arn_ref(
                            src_resource=db_id or f"db-{di}",
                            arn=str(db.get("DBInstanceArn") or ""),
                            via="rds_instance_arn",
                            json_pointer=f"/DBInstances/{di}/DBInstanceArn",
                        )
                        if ref:
                            refs.append(ref)

                    cluster_page = paginate(
                        rds,
                        "describe_db_clusters",
                        result_key=C.RDS_CLUSTERS_RESULT,
                    )
                    region_truncated = region_truncated or cluster_page.truncated
                    for ci, cluster in enumerate(cluster_page.items):
                        cid = str(cluster.get("DBClusterIdentifier") or "")
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "RDS-Aurora",
                                cid,
                                str(cluster.get("Engine") or ""),
                            ]
                        )
                        ref = _arn_ref(
                            src_resource=cid or f"cluster-{ci}",
                            arn=str(cluster.get("DBClusterArn") or ""),
                            via="rds_cluster_arn",
                            json_pointer=f"/DBClusters/{ci}/DBClusterArn",
                        )
                        if ref:
                            refs.append(ref)

                    eks_page = paginate(
                        eks,
                        "list_clusters",
                        result_key=C.EKS_CLUSTERS_RESULT,
                    )
                    region_truncated = region_truncated or eks_page.truncated
                    for name in eks_page.items:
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
                        for field, via in (
                            ("arn", "eks_cluster_arn"),
                            ("roleArn", "eks_role_arn"),
                        ):
                            ref = _arn_ref(
                                src_resource=str(name),
                                arn=str(desc.get(field) or ""),
                                via=via,
                                json_pointer=f"/cluster/{field}",
                            )
                            if ref:
                                refs.append(ref)

                    cache_page = paginate(
                        cache,
                        "describe_cache_clusters",
                        result_key=C.CACHE_CLUSTERS_RESULT,
                    )
                    region_truncated = region_truncated or cache_page.truncated
                    for c in cache_page.items:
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
                        return rows_e, rows_d, refs, region_truncated
                    raise
                return rows_e, rows_d, refs, region_truncated

            with ThreadPoolExecutor(max_workers=min(region_workers, max(1, len(region_names)))) as pool:
                futs = [pool.submit(_region_work, r) for r in region_names]
                for fut in as_completed(futs):
                    e, d, refs, t = fut.result()
                    local_ec2.extend(e)
                    local_data.extend(d)
                    local_arns.extend(refs)
                    truncated = truncated or t
            return {
                "ec2": local_ec2,
                "data": local_data,
                "arn_refs": local_arns,
                "truncated": truncated,
            }

        result = guarded("inventory", reasons.INVENTORY_HOW, _run)
        if result.status == "ok":
            return (
                account_id,
                "ok",
                list((result.data or {}).get("ec2") or []),
                list((result.data or {}).get("data") or []),
                list((result.data or {}).get("arn_refs") or []),
                bool((result.data or {}).get("truncated")),
            )
        if result.status == "insufficient":
            return account_id, "not_enabled", [], [], [], False
        if result.status == "denied":
            return account_id, "denied", [], [], [], False
        return account_id, "error", [], [], [], False

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_for_account, a) for a in account_ids]
        for fut in as_completed(futs):
            aid, status, e, d, refs, trunc = fut.result()
            per_account[aid] = status
            ec2_rows.extend(e)
            data_rows.extend(d)
            arn_refs.extend(refs)
            any_truncated = any_truncated or trunc

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={
                "ec2_rows": ec2_rows,
                "data_rows": data_rows,
                "arn_refs": arn_refs,
                "per_account_status": per_account,
                "truncated": any_truncated,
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
