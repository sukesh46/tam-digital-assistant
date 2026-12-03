"""Inventory collector (per account × region). Full region scan; no silent truncation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import contracts as C
from agent.pipeline.collectors import posture as P
from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import make_client, paginate, submit_with_context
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


_SKIP_CODES = frozenset(
    {"OptInRequired", "AuthFailure", "UnauthorizedOperation", "AccessDenied", "AccessDeniedException"}
)
POSTURE_KEYS = (
    "ec2_posture",
    "rds_posture",
    "eks_posture",
    "cache_posture",
    "nat_rows",
    "idle_eip_rows",
    "lb_rows",
    "open_sg_rows",
)


def _network_posture(
    session: Any, *, account_id: str, region: str
) -> tuple[dict[str, list[dict[str, Any]]], bool, bool]:
    """NAT gateways, idle Elastic IPs, internet-facing LBs, world-open security groups.

    Returns (rows, collected, truncated). A role that predates these read actions
    is skipped (collected=False) instead of failing the whole inventory: posture
    is additive and the deck says when network data is unavailable.
    """
    ec2 = make_client(session, "ec2", region_name=region)
    elb = make_client(session, "elbv2", region_name=region)
    try:
        nat = paginate(ec2, "describe_nat_gateways", result_key=C.EC2_NAT_RESULT)
        eips = paginate(ec2, "describe_addresses", result_key=C.EC2_ADDRESSES_RESULT)
        lbs = paginate(elb, "describe_load_balancers", result_key=C.ELBV2_LB_RESULT)
        sgs = paginate(ec2, "describe_security_groups", result_key=C.EC2_SG_RESULT)
    except ClientError as exc:
        if (exc.response or {}).get("Error", {}).get("Code") in _SKIP_CODES:
            return {}, False, False
        raise
    rows = {
        "nat_rows": P.nat_gateway_rows(nat.items, account_id=account_id, region=region),
        "idle_eip_rows": P.idle_eip_rows(eips.items, account_id=account_id, region=region),
        "lb_rows": P.internet_facing_lb_rows(lbs.items, account_id=account_id, region=region),
        "open_sg_rows": P.open_security_groups(sgs.items, account_id=account_id, region=region),
    }
    return rows, True, any(r.truncated for r in (nat, eips, lbs, sgs))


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
    posture: dict[str, list[dict[str, Any]]] = {k: [] for k in POSTURE_KEYS}
    network_regions_ok = 0
    any_truncated = False

    def _for_account(
        account_id: str,
    ) -> tuple[str, str, list[list[str]], list[list[str]], list[dict[str, str]], bool, dict[str, Any]]:
        def _run() -> dict[str, Any]:
            session = session_factory(account_id)
            region_names = enabled_regions(session, home_region=home_region)
            local_ec2: list[list[str]] = []
            local_data: list[list[str]] = []
            local_arns: list[dict[str, str]] = []
            local_post: dict[str, Any] = {k: [] for k in POSTURE_KEYS}
            local_post["network_regions_ok"] = 0
            truncated = False

            def _region_work(
                region: str,
            ) -> tuple[list[list[str]], list[list[str]], list[dict[str, str]], bool, dict[str, Any]]:
                rows_e: list[list[str]] = []
                rows_d: list[list[str]] = []
                refs: list[dict[str, str]] = []
                post: dict[str, Any] = {k: [] for k in POSTURE_KEYS}
                post["network_regions_ok"] = 0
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
                            post["ec2_posture"].append(
                                P.ec2_posture(inst, account_id=account_id, region=region)
                            )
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
                        post["rds_posture"].append(
                            P.rds_instance_posture(db, account_id=account_id, region=region)
                        )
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
                        post["rds_posture"].append(
                            P.rds_cluster_posture(cluster, account_id=account_id, region=region)
                        )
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
                        post["eks_posture"].append(
                            P.eks_posture(desc, account_id=account_id, region=region, name=str(name))
                        )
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
                        post["cache_posture"].append(
                            P.cache_posture(c, account_id=account_id, region=region)
                        )
                        rows_d.append(
                            [
                                account_id,
                                region,
                                "ElastiCache",
                                str(c.get("CacheClusterId") or ""),
                                str(c.get("CacheNodeType") or ""),
                            ]
                        )
                    net_rows, net_ok, net_trunc = _network_posture(
                        session, account_id=account_id, region=region
                    )
                    if net_ok:
                        post["network_regions_ok"] = 1
                        region_truncated = region_truncated or net_trunc
                        for key, rows in net_rows.items():
                            post[key].extend(rows)
                except ClientError as exc:
                    code = (exc.response or {}).get("Error", {}).get("Code")
                    if code in {"OptInRequired", "AuthFailure", "UnauthorizedOperation"}:
                        return rows_e, rows_d, refs, region_truncated, post
                    raise
                return rows_e, rows_d, refs, region_truncated, post

            with ThreadPoolExecutor(max_workers=min(region_workers, max(1, len(region_names)))) as pool:
                futs = [submit_with_context(pool, _region_work, r) for r in region_names]
                for fut in as_completed(futs):
                    e, d, refs, t, post = fut.result()
                    local_ec2.extend(e)
                    local_data.extend(d)
                    local_arns.extend(refs)
                    truncated = truncated or t
                    for key in POSTURE_KEYS:
                        local_post[key].extend(post.get(key) or [])
                    local_post["network_regions_ok"] += int(post.get("network_regions_ok") or 0)
            return {
                "ec2": local_ec2,
                "data": local_data,
                "arn_refs": local_arns,
                "truncated": truncated,
                "posture": local_post,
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
                dict((result.data or {}).get("posture") or {}),
            )
        if result.status == "insufficient":
            return account_id, "not_enabled", [], [], [], False, {}
        if result.status == "denied":
            return account_id, "denied", [], [], [], False, {}
        return account_id, "error", [], [], [], False, {}

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [submit_with_context(pool, _for_account, a) for a in account_ids]
        for fut in as_completed(futs):
            aid, status, e, d, refs, trunc, post = fut.result()
            per_account[aid] = status
            ec2_rows.extend(e)
            data_rows.extend(d)
            arn_refs.extend(refs)
            any_truncated = any_truncated or trunc
            for key in POSTURE_KEYS:
                posture[key].extend(post.get(key) or [])
            network_regions_ok += int(post.get("network_regions_ok") or 0)

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={
                "ec2_rows": ec2_rows,
                "data_rows": data_rows,
                "arn_refs": arn_refs,
                **{k: posture[k] for k in POSTURE_KEYS},
                "posture_collected": True,
                # True when at least one Region returned network data; False means the
                # role lacks the (newer) network read actions: say so, don't report zeros.
                "network_collected": network_regions_ok > 0,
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
