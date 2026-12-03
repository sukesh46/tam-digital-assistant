"""Cross-account reference collectors (network describes + RAM + org list).

Detection is metadata only — never triggers privileged follow-up calls.
Policy sampling is gated by ``XREF_POLICY_SAMPLE_CAP`` (default 0 = off).
"""

from __future__ import annotations

import hashlib
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Iterable

from botocore.exceptions import ClientError

from agent.pipeline.collectors import contracts as C
from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.aws_calls import make_client, paginate, submit_with_context
from agent.pipeline.collectors.base import Result, guarded
from agent.pipeline.collectors.regions import enabled_regions
from agent.pipeline.xref.classify import classify_reference
from agent.pipeline.xref.extract import accounts_in_arn, extract_from_named_fields
from agent.pipeline.xref.records import EvidencePtr, XRef
from config.settings import load_settings

log = logging.getLogger(__name__)

SessionFactory = Callable[[str], Any]
_ACCOUNT_RE = re.compile(r"^\d{12}$")


def _ptr(s3_key: str, json_pointer: str) -> EvidencePtr:
    return EvidencePtr(s3_key=s3_key, json_pointer=json_pointer)


def _xref(
    *,
    src_account: str,
    src_resource: str,
    dst_account: str,
    via: str,
    kind: str,
    s3_key: str,
    json_pointer: str,
) -> dict[str, Any]:
    return XRef(
        src_account=src_account,
        src_resource=src_resource,
        dst_account=dst_account,
        via=via,
        kind=kind,
        evidence_ptr=_ptr(s3_key, json_pointer),
    ).to_dict()


def list_org_accounts(orgs_client: Any) -> list[str] | None:
    """Page through Organizations ListAccounts. None if the API is unavailable.

    MaxResults max is 20; follow NextToken even through empty pages.
    """
    try:
        page = paginate(
            orgs_client,
            "list_accounts",
            result_key=C.ORGS_ACCOUNTS_RESULT,
            page_size=20,
        )
    except ClientError as exc:
        code = str((exc.response or {}).get("Error", {}).get("Code") or "")
        log.info("organizations.ListAccounts unavailable: %s", code)
        return None
    except Exception as exc:  # noqa: BLE001
        log.info("organizations.ListAccounts failed: %s", type(exc).__name__)
        return None
    ids: list[str] = []
    for acct in page.items:
        aid = str(acct.get("Id") or "")
        if _ACCOUNT_RE.match(aid):
            ids.append(aid)
    return ids


def _classify_dst(
    dst: str,
    *,
    scanned: str,
    selected: Iterable[str],
    org_ids: Iterable[str] | None,
) -> str:
    return classify_reference(
        dst,
        scanned_account=scanned,
        selected_accounts=selected,
        org_account_ids=org_ids,
    )


def _region_network_refs(
    *,
    session: Any,
    account_id: str,
    region: str,
    selected: frozenset[str],
    org_ids: frozenset[str] | None,
    evidence_prefix: str,
) -> tuple[list[dict[str, Any]], bool]:
    """Describe peering / TGW / SG / VPC endpoints in one Region."""
    refs: list[dict[str, Any]] = []
    truncated = False
    ec2 = make_client(session, "ec2", region_name=region)
    key = f"{evidence_prefix}/network/{region}.json"

    peering = paginate(
        ec2,
        "describe_vpc_peering_connections",
        result_key=C.EC2_PEERING_RESULT,
    )
    truncated = truncated or peering.truncated
    for i, conn in enumerate(peering.items):
        pcx = str(conn.get("VpcPeeringConnectionId") or f"pcx-{i}")
        for side, path in (
            ("RequesterVpcInfo", f"/{C.EC2_PEERING_RESULT}/{i}/RequesterVpcInfo/OwnerId"),
            ("AccepterVpcInfo", f"/{C.EC2_PEERING_RESULT}/{i}/AccepterVpcInfo/OwnerId"),
        ):
            info = conn.get(side) or {}
            owner = str(info.get("OwnerId") or "")
            if not _ACCOUNT_RE.match(owner):
                continue
            kind = _classify_dst(
                owner, scanned=account_id, selected=selected, org_ids=org_ids
            )
            if kind == "self":
                continue
            refs.append(
                _xref(
                    src_account=account_id,
                    src_resource=pcx,
                    dst_account=owner,
                    via="vpc_peering",
                    kind=kind,
                    s3_key=key,
                    json_pointer=path,
                )
            )

    tgw = paginate(
        ec2,
        "describe_transit_gateway_attachments",
        result_key=C.EC2_TGW_ATTACH_RESULT,
    )
    truncated = truncated or tgw.truncated
    for i, att in enumerate(tgw.items):
        att_id = str(att.get("TransitGatewayAttachmentId") or f"tgw-attach-{i}")
        for field, ptr_suffix in (
            ("ResourceOwnerId", "ResourceOwnerId"),
            ("TransitGatewayOwnerId", "TransitGatewayOwnerId"),
        ):
            owner = str(att.get(field) or "")
            if not _ACCOUNT_RE.match(owner):
                continue
            kind = _classify_dst(
                owner, scanned=account_id, selected=selected, org_ids=org_ids
            )
            if kind == "self":
                continue
            refs.append(
                _xref(
                    src_account=account_id,
                    src_resource=att_id,
                    dst_account=owner,
                    via="tgw_attachment",
                    kind=kind,
                    s3_key=key,
                    json_pointer=f"/{C.EC2_TGW_ATTACH_RESULT}/{i}/{ptr_suffix}",
                )
            )

    sgs = paginate(
        ec2,
        "describe_security_groups",
        result_key=C.EC2_SG_RESULT,
    )
    truncated = truncated or sgs.truncated
    for i, sg in enumerate(sgs.items):
        sg_id = str(sg.get("GroupId") or f"sg-{i}")
        for pi, perm in enumerate(sg.get("IpPermissions") or []):
            for ui, pair in enumerate(perm.get("UserIdGroupPairs") or []):
                uid = str(pair.get("UserId") or "")
                if not _ACCOUNT_RE.match(uid):
                    continue
                kind = _classify_dst(
                    uid, scanned=account_id, selected=selected, org_ids=org_ids
                )
                if kind == "self":
                    continue
                refs.append(
                    _xref(
                        src_account=account_id,
                        src_resource=sg_id,
                        dst_account=uid,
                        via="security_group",
                        kind=kind,
                        s3_key=key,
                        json_pointer=(
                            f"/{C.EC2_SG_RESULT}/{i}/IpPermissions/{pi}"
                            f"/UserIdGroupPairs/{ui}/UserId"
                        ),
                    )
                )

    vpce = paginate(
        ec2,
        "describe_vpc_endpoints",
        result_key=C.EC2_VPCE_RESULT,
    )
    truncated = truncated or vpce.truncated
    for i, ep in enumerate(vpce.items):
        ep_id = str(ep.get("VpcEndpointId") or f"vpce-{i}")
        owner = str(ep.get("OwnerId") or "")
        if not _ACCOUNT_RE.match(owner):
            continue
        kind = _classify_dst(
            owner, scanned=account_id, selected=selected, org_ids=org_ids
        )
        if kind == "self":
            continue
        refs.append(
            _xref(
                src_account=account_id,
                src_resource=ep_id,
                dst_account=owner,
                via="vpc_endpoint",
                kind=kind,
                s3_key=key,
                json_pointer=f"/{C.EC2_VPCE_RESULT}/{i}/OwnerId",
            )
        )

    return refs, truncated


def _ram_refs(
    *,
    session: Any,
    account_id: str,
    home_region: str,
    selected: frozenset[str],
    org_ids: frozenset[str] | None,
    evidence_prefix: str,
) -> tuple[list[dict[str, Any]], bool]:
    """RAM shares owned by OTHER-ACCOUNTS + principals."""
    refs: list[dict[str, Any]] = []
    truncated = False
    # ASSUMPTION: RAM control-plane endpoint follows the session home region.
    ram = make_client(session, "ram", region_name=home_region)
    key = f"{evidence_prefix}/ram.json"

    shares = paginate(
        ram,
        "get_resource_shares",
        result_key=C.RAM_SHARES_RESULT,
        resourceOwner="OTHER-ACCOUNTS",
    )
    truncated = truncated or shares.truncated
    for i, share in enumerate(shares.items):
        owner = str(share.get("owningAccountId") or "")
        arn = str(share.get("resourceShareArn") or f"share-{i}")
        if not _ACCOUNT_RE.match(owner):
            # Fall back to ARN account segment
            found = accounts_in_arn(arn)
            owner = found[0] if found else ""
        if not _ACCOUNT_RE.match(owner):
            continue
        kind = _classify_dst(
            owner, scanned=account_id, selected=selected, org_ids=org_ids
        )
        if kind == "self":
            continue
        refs.append(
            _xref(
                src_account=account_id,
                src_resource=arn,
                dst_account=owner,
                via="ram_share",
                kind=kind,
                s3_key=key,
                json_pointer=f"/{C.RAM_SHARES_RESULT}/{i}/owningAccountId",
            )
        )

    principals = paginate(
        ram,
        "list_principals",
        result_key=C.RAM_PRINCIPALS_RESULT,
        resourceOwner="OTHER-ACCOUNTS",
    )
    truncated = truncated or principals.truncated
    for i, principal in enumerate(principals.items):
        pid = str(principal.get("id") or "")
        dst = pid if _ACCOUNT_RE.match(pid) else (
            accounts_in_arn(pid)[0] if accounts_in_arn(pid) else ""
        )
        if not _ACCOUNT_RE.match(dst):
            continue
        kind = _classify_dst(
            dst, scanned=account_id, selected=selected, org_ids=org_ids
        )
        if kind == "self":
            continue
        refs.append(
            _xref(
                src_account=account_id,
                src_resource=str(principal.get("resourceShareArn") or pid),
                dst_account=dst,
                via="ram_principal",
                kind=kind,
                s3_key=key,
                json_pointer=f"/{C.RAM_PRINCIPALS_RESULT}/{i}/id",
            )
        )
    return refs, truncated


def sample_policy_targets(
    resource_arns: list[str], *, cap: int
) -> list[str]:
    """Deterministic sample of resource ARNs for optional policy fetch.

    Default cap 0 means off — never enable bulk policy calls by accident.
    """
    if cap <= 0 or not resource_arns:
        return []
    ranked = sorted(
        resource_arns,
        key=lambda a: hashlib.sha256(a.encode("utf-8")).hexdigest(),
    )
    return ranked[:cap]


def classify_arn_refs(
    arn_refs: list[dict[str, Any]],
    *,
    scanned_account: str,
    selected_accounts: Iterable[str],
    org_account_ids: Iterable[str] | None,
) -> list[dict[str, Any]]:
    """Turn inventory-harvested ARN refs into classified XRef dicts."""
    selected = frozenset(str(a) for a in selected_accounts)
    org = (
        frozenset(str(a) for a in org_account_ids)
        if org_account_ids is not None
        else None
    )
    out: list[dict[str, Any]] = []
    for item in arn_refs:
        dst = str(item.get("dst_account") or "")
        if not _ACCOUNT_RE.match(dst):
            continue
        kind = _classify_dst(
            dst, scanned=scanned_account, selected=selected, org_ids=org
        )
        if kind == "self":
            continue
        out.append(
            _xref(
                src_account=scanned_account,
                src_resource=str(item.get("src_resource") or ""),
                dst_account=dst,
                via=str(item.get("via") or "arn"),
                kind=kind,
                s3_key=str(item.get("s3_key") or ""),
                json_pointer=str(item.get("json_pointer") or ""),
            )
        )
    return out


def harvest_named_field_refs(
    obj: Any,
    *,
    scanned_account: str,
    selected_accounts: Iterable[str],
    org_account_ids: Iterable[str] | None,
    s3_key: str,
    via: str,
) -> list[dict[str, Any]]:
    """Classify accounts found only in named fields of an already-fetched object."""
    selected = frozenset(str(a) for a in selected_accounts)
    org = (
        frozenset(str(a) for a in org_account_ids)
        if org_account_ids is not None
        else None
    )
    out: list[dict[str, Any]] = []
    for acct, ptr in extract_from_named_fields(obj):
        kind = _classify_dst(
            acct, scanned=scanned_account, selected=selected, org_ids=org
        )
        if kind == "self":
            continue
        out.append(
            _xref(
                src_account=scanned_account,
                src_resource=ptr.rsplit("/", 1)[-1],
                dst_account=acct,
                via=via,
                kind=kind,
                s3_key=s3_key,
                json_pointer=ptr,
            )
        )
    return out


def collect_cross_account(
    *,
    session_factory: SessionFactory,
    account_ids: list[str],
    home_region: str,
    selected_accounts: list[str] | None = None,
    org_account_ids: list[str] | None = None,
    max_workers: int = 6,
    region_concurrency: int | None = None,
    try_list_org_accounts: bool = True,
    job_id: str = "_",
) -> Result:
    """Per-account network + RAM xref collection."""
    settings = load_settings()
    region_workers = region_concurrency or settings.PER_ACCOUNT_REGION_CAP
    selected = frozenset(selected_accounts or account_ids)
    org_ids: frozenset[str] | None
    if org_account_ids is not None:
        org_ids = frozenset(org_account_ids)
    else:
        org_ids = None

    # Policy sampling stays off unless explicitly raised (Phase 4.2.3).
    _ = settings.XREF_POLICY_SAMPLE_CAP

    per_account: dict[str, str] = {}
    all_refs: list[dict[str, Any]] = []
    any_truncated = False
    org_list_status = "skipped"

    def _for_account(account_id: str) -> tuple[str, str, list[dict[str, Any]], bool, str]:
        def _run() -> dict[str, Any]:
            session = session_factory(account_id)
            local_org = org_ids
            local_org_status = "provided" if org_ids is not None else "unavailable"
            if org_ids is None and try_list_org_accounts:
                try:
                    orgs = make_client(
                        session, "organizations", region_name=home_region
                    )
                    listed = list_org_accounts(orgs)
                    if listed is not None:
                        local_org = frozenset(listed)
                        local_org_status = "listed"
                    else:
                        local_org_status = "unavailable"
                except Exception:  # noqa: BLE001
                    local_org_status = "unavailable"
                    local_org = None

            region_names = enabled_regions(session, home_region=home_region)
            evidence_prefix = f"jobs/{job_id}/raw/{account_id}/cross_account"
            refs: list[dict[str, Any]] = []
            truncated = False

            def _region_work(region: str) -> tuple[list[dict[str, Any]], bool]:
                try:
                    return _region_network_refs(
                        session=session,
                        account_id=account_id,
                        region=region,
                        selected=selected,
                        org_ids=local_org,
                        evidence_prefix=evidence_prefix,
                    )
                except ClientError as exc:
                    code = (exc.response or {}).get("Error", {}).get("Code")
                    if code in {"OptInRequired", "AuthFailure", "UnauthorizedOperation"}:
                        return [], False
                    raise

            with ThreadPoolExecutor(
                max_workers=min(region_workers, max(1, len(region_names)))
            ) as pool:
                futs = [submit_with_context(pool, _region_work, r) for r in region_names]
                for fut in as_completed(futs):
                    r, t = fut.result()
                    refs.extend(r)
                    truncated = truncated or t

            try:
                ram_r, ram_t = _ram_refs(
                    session=session,
                    account_id=account_id,
                    home_region=home_region,
                    selected=selected,
                    org_ids=local_org,
                    evidence_prefix=evidence_prefix,
                )
                refs.extend(ram_r)
                truncated = truncated or ram_t
            except ClientError as exc:
                code = str((exc.response or {}).get("Error", {}).get("Code") or "")
                log.info("RAM xref skipped for %s: %s", account_id, code)

            return {
                "refs": refs,
                "truncated": truncated,
                "org_list_status": local_org_status,
            }

        result = guarded("cross_account", reasons.CROSS_ACCOUNT_HOW, _run)
        if result.status == "ok":
            data = result.data or {}
            return (
                account_id,
                "ok",
                list(data.get("refs") or []),
                bool(data.get("truncated")),
                str(data.get("org_list_status") or "unavailable"),
            )
        if result.status == "insufficient":
            return account_id, "not_enabled", [], False, "unavailable"
        if result.status == "denied":
            return account_id, "denied", [], False, "unavailable"
        return account_id, "error", [], False, "unavailable"

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [submit_with_context(pool, _for_account, a) for a in account_ids]
        for fut in as_completed(futs):
            aid, status, refs, trunc, org_st = fut.result()
            per_account[aid] = status
            all_refs.extend(refs)
            any_truncated = any_truncated or trunc
            if org_st == "listed":
                org_list_status = "listed"
            elif org_st == "provided" and org_list_status == "skipped":
                org_list_status = "provided"
            elif org_list_status == "skipped":
                org_list_status = org_st

    if any(v == "ok" for v in per_account.values()):
        return Result(
            status="ok",
            data={
                "refs": all_refs,
                "per_account_status": per_account,
                "truncated": any_truncated,
                "org_list_status": org_list_status,
                "policy_sample_cap": settings.XREF_POLICY_SAMPLE_CAP,
            },
            per_account=per_account,
        )
    if all(v == "denied" for v in per_account.values()):
        return Result(
            status="denied",
            reason=reasons.DENIED,
            how_to_enable=reasons.DENIED_HOW,
            per_account=per_account,
        )
    if all(v == "not_enabled" for v in per_account.values()):
        return Result(
            status="insufficient",
            reason=reasons.CROSS_ACCOUNT,
            how_to_enable=reasons.CROSS_ACCOUNT_HOW,
            per_account=per_account,
        )
    return Result(
        status="error",
        reason=reasons.ERROR,
        how_to_enable=reasons.ERROR_HOW,
        per_account=per_account,
    )
