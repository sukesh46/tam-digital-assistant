"""Posture flows collector → merge → canonical → facts → presentation tables."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

from agent.pipeline.collectors.inventory import collect_inventory
from agent.pipeline.normalise.collation import merge_envelopes_in_memory
from tests.test_inventory_posture import _Session

bsd = importlib.import_module("agent.pipeline.normalise.build_slide_data")
RAW = Path(bsd.__file__).resolve().parent / "fixtures" / "raw_all_ok.json"
A, B = "111111111111", "222222222222"


def _member(account: str, deny_network: bool = False) -> dict:
    res = collect_inventory(
        session_factory=lambda _a: _Session(deny_network), account_ids=[account], home_region="us-east-1"
    )
    return {"kind": "collect_account", "account_id": account, "sources": {"inventory": {
        "status": res.status, "data": res.data, "per_account": res.per_account}}}


def _slide(members: list[dict]) -> dict:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    raw.update(merge_envelopes_in_memory(members=members, payer=None))
    return bsd.build_slide_data(
        raw, customer_name="Acme", account_ids=[m["account_id"] for m in members],
        period_start="2026-07-01", period_end="2026-10-01",
    )


def _facts(slide: dict) -> dict[str, dict]:
    return {f["id"]: f for f in slide["inventory"]["facts"]}


def test_posture_facts_cover_both_accounts() -> None:
    slide = _slide([_member(A), _member(B)])
    f = _facts(slide)
    assert f["inventory.graviton_share"]["value"] == "50.0"
    assert f["inventory.imdsv1_allowed"]["value"] == "2"          # one per account
    assert sorted(f["inventory.imdsv1_allowed"]["accounts"]) == [A, B]
    assert f["inventory.rds_without_failover"]["value"] == "2"
    assert f["inventory.eks_open_endpoints"]["value"] == "2"
    assert f["inventory.open_admin_sgs"]["value"] == "2"
    assert f["inventory.idle_eips"]["value"] == "2"


def test_inventory_tables_are_per_account_rollups() -> None:
    inv = _slide([_member(A), _member(B)])["inventory"]["data"]
    ec2 = inv["ec2_posture"]
    assert ec2["headers"][0] == "Account"
    assert [r[0] for r in ec2["rows"]] == [A, B]
    assert ec2["rows"][0][1:] == ["2", "1", "1", "1", "2"]  # running, IMDSv1, Graviton, public, AZs
    assert inv["network"]["rows"][0][1:] == ["1", "1", "1", "1"]
    assert inv["eks"]["rows"][0][4] == "open to internet"


def test_missing_network_actions_means_no_network_facts_or_table() -> None:
    slide = _slide([_member(A, deny_network=True)])
    ids = set(_facts(slide))
    assert "inventory.graviton_share" in ids
    assert not any(i in ids for i in ("inventory.nat_gateways", "inventory.idle_eips", "inventory.open_admin_sgs"))
    assert "network" not in slide["inventory"]["data"]


def test_legacy_inventory_without_posture_has_no_posture_facts() -> None:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    slide = bsd.build_slide_data(
        raw, customer_name="Acme", account_ids=[A], period_start="2026-07-01", period_end="2026-10-01"
    )
    assert not any(i.startswith("inventory.graviton") for i in _facts(slide))
