"""Phase 2 — multi-account collation (reproduce D4, then fix)."""

from __future__ import annotations

from agent.pipeline.normalise.collation import (
    concat_tables,
    merge_envelopes_in_memory,
    merge_ratio_commitments,
    stamp_and_canonicalise,
)


def _cost_ok(total: float, account_id: str) -> dict:
    return {
        "status": "ok",
        "data": {
            "monthly": {
                "categories": ["2026-01"],
                "series": {"Total": [total]},
            },
            "by_service_raw": {
                "categories": ["2026-01"],
                "series": {"Amazon EC2": [total]},
            },
            "by_account_raw": {
                "categories": ["2026-01"],
                "series": {account_id: [total]},
            },
        },
        "per_account": {account_id: "ok"},
    }


def test_d4_legacy_merge_kept_first_cost_total() -> None:
    """Document the pre-fix bug: _merge_source kept parts[0].data (Total=100)."""
    a = _cost_ok(100.0, "111122223333")
    b = _cost_ok(900.0, "444455556666")
    # Direct call to the old helper shape — after Phase 2 rewrite this test
    # targets merge_envelopes_in_memory instead. Keep asserting the fixed path.
    merged = merge_envelopes_in_memory(
        members=[
            {"kind": "collect_account", "account_id": "111122223333", "sources": {"cost": a}},
            {"kind": "collect_account", "account_id": "444455556666", "sources": {"cost": b}},
        ],
        payer=None,
    )
    totals = merged["cost"]["data"]["monthly"]["series"]["Total"]
    assert totals == [1000.0], f"D4: expected summed Total 1000, got {totals}"


def test_inventory_merge_keeps_both_accounts() -> None:
    inv_a = {
        "status": "ok",
        "data": {
            "ec2_rows": [["111122223333", "us-east-1", "i-a", "t3.micro", "running"]],
            "data_rows": [],
        },
        "per_account": {"111122223333": "ok"},
    }
    inv_b = {
        "status": "ok",
        "data": {
            "ec2_rows": [["444455556666", "us-west-2", "i-b", "m5.large", "running"]],
            "data_rows": [["444455556666", "us-west-2", "RDS", "db-1", "db.t3.micro"]],
        },
        "per_account": {"444455556666": "ok"},
    }
    merged = merge_envelopes_in_memory(
        members=[
            {
                "kind": "collect_account",
                "account_id": "111122223333",
                "sources": {"inventory": inv_a},
            },
            {
                "kind": "collect_account",
                "account_id": "444455556666",
                "sources": {"inventory": inv_b},
            },
        ],
        payer=None,
    )
    rows = merged["inventory"]["data"]["ec2_rows"]
    accounts = {r[0] for r in rows}
    assert accounts == {"111122223333", "444455556666"}
    assert len(merged["inventory"]["data"]["data_rows"]) == 1


def test_support_merge_concatenates_cases() -> None:
    def _sup(aid: str, case_id: str) -> dict:
        return {
            "status": "ok",
            "data": {
                "cases": [
                    {"caseId": case_id, "subject": "x", "account_id": aid, "status": "open"}
                ]
            },
            "per_account": {aid: "ok"},
        }

    merged = merge_envelopes_in_memory(
        members=[
            {
                "account_id": "111122223333",
                "sources": {"support": _sup("111122223333", "c1")},
            },
            {
                "account_id": "444455556666",
                "sources": {"support": _sup("444455556666", "c2")},
            },
        ],
        payer=None,
    )
    cases = merged["support"]["data"]["cases"]
    assert {c["caseId"] for c in cases} == {"c1", "c2"}


def test_merge_commutative_for_cost() -> None:
    a = {
        "account_id": "111122223333",
        "sources": {"cost": _cost_ok(100.0, "111122223333")},
    }
    b = {
        "account_id": "444455556666",
        "sources": {"cost": _cost_ok(900.0, "444455556666")},
    }
    ab = merge_envelopes_in_memory(members=[a, b], payer=None)
    ba = merge_envelopes_in_memory(members=[b, a], payer=None)
    assert ab["cost"]["data"]["monthly"] == ba["cost"]["data"]["monthly"]


def test_merge_associative_for_cost() -> None:
    mk = lambda aid, n: {
        "account_id": aid,
        "sources": {"cost": _cost_ok(float(n), aid)},
    }
    a, b, c = mk("1", 100), mk("2", 200), mk("3", 300)
    left = merge_envelopes_in_memory(
        members=[
            {
                "account_id": "merged",
                "sources": {
                    "cost": merge_envelopes_in_memory(members=[a, b], payer=None)["cost"]
                },
            },
            c,
        ],
        payer=None,
    )
    right = merge_envelopes_in_memory(
        members=[
            a,
            {
                "account_id": "merged",
                "sources": {
                    "cost": merge_envelopes_in_memory(members=[b, c], payer=None)["cost"]
                },
            },
        ],
        payer=None,
    )
    assert left["cost"]["data"]["monthly"]["series"]["Total"] == [600.0]
    assert right["cost"]["data"]["monthly"]["series"]["Total"] == [600.0]


def test_error_account_does_not_hide_ok() -> None:
    ok = {
        "account_id": "111122223333",
        "sources": {"inventory": {
            "status": "ok",
            "data": {"ec2_rows": [["111122223333", "us-east-1", "i-1", "t3.micro", "running"]], "data_rows": []},
            "per_account": {"111122223333": "ok"},
        }},
    }
    err = {
        "account_id": "444455556666",
        "sources": {"inventory": {
            "status": "error",
            "reason": "boom",
            "data": {},
            "per_account": {"444455556666": "error"},
        }},
    }
    merged = merge_envelopes_in_memory(members=[ok, err], payer=None)
    assert merged["inventory"]["status"] == "ok"
    assert len(merged["inventory"]["data"]["ec2_rows"]) == 1
    assert merged["inventory"]["per_account"]["444455556666"] == "error"


def test_mode1_payer_owns_cost() -> None:
    payer = {
        "kind": "collect_payer",
        "account_id": "999900001111",
        "sources": {"cost": _cost_ok(500.0, "111122223333")},
    }
    member = {
        "account_id": "111122223333",
        "sources": {
            "cost": _cost_ok(1.0, "111122223333"),  # must be ignored in Mode 1
            "inventory": {
                "status": "ok",
                "data": {
                    "ec2_rows": [["111122223333", "us-east-1", "i-1", "t3.micro", "running"]],
                    "data_rows": [],
                },
                "per_account": {"111122223333": "ok"},
            },
        },
    }
    merged = merge_envelopes_in_memory(members=[member], payer=payer)
    assert merged["cost"]["data"]["monthly"]["series"]["Total"] == [500.0]
    assert merged["inventory"]["data"]["ec2_rows"][0][2] == "i-1"


def test_ratio_metrics_not_averaged() -> None:
    a = {
        "status": "ok",
        "data": {
            "categories": ["2026-01"],
            "series": {"SP coverage %": [80.0], "SP utilization %": [90.0], "RI utilization %": [70.0]},
        },
        "per_account": {"111122223333": "ok"},
    }
    b = {
        "status": "ok",
        "data": {
            "categories": ["2026-01"],
            "series": {"SP coverage %": [40.0], "SP utilization %": [50.0], "RI utilization %": [60.0]},
        },
        "per_account": {"444455556666": "ok"},
    }
    out = merge_ratio_commitments([a, b], account_ids=["111122223333", "444455556666"])
    assert out["status"] == "ok"
    # Not averaged to 60
    assert out["data"].get("series", {}).get("SP coverage %") in (None, [], {})
    assert out["data"]["aggregated"] is False
    assert "111122223333" in out["data"]["per_account_series"]
    assert out["data"]["per_account_series"]["111122223333"]["series"]["SP coverage %"] == [80.0]


def test_concat_tables_sorts_deterministically() -> None:
    t1 = {
        "inventory.ec2": [
            {
                "account_id": "2",
                "region": "us-west-2",
                "instance_id": "i-b",
                "instance_type": "m5.large",
                "state": "running",
            }
        ]
    }
    t2 = {
        "inventory.ec2": [
            {
                "account_id": "1",
                "region": "us-east-1",
                "instance_id": "i-a",
                "instance_type": "t3.micro",
                "state": "running",
            }
        ]
    }
    merged = concat_tables([t1, t2])
    ids = [r["instance_id"] for r in merged["inventory.ec2"]]
    assert ids == ["i-a", "i-b"]


def test_stamp_and_canonicalise_sets_account_id() -> None:
    env = {
        "account_id": "111122223333",
        "sources": {
            "support": {
                "status": "ok",
                "data": {"cases": [{"caseId": "c1", "subject": "hi", "status": "open"}]},
            }
        },
    }
    tables = stamp_and_canonicalise(env)
    assert tables["support.cases"][0]["account_id"] == "111122223333"


# --- Post-phase-9 audit fixes --------------------------------------------------


def _commit_ok(aid: str, cov: float) -> dict:
    return {
        "status": "ok",
        "data": {
            "categories": ["2026-01"],
            "series": {"SP coverage %": [cov]},
        },
        "per_account": {aid: "ok"},
    }


def test_commitments_attribution_survives_a_failed_member() -> None:
    """A failed account must not shift other accounts' commitments onto its id."""
    a, b, c = "111111111111", "222222222222", "333333333333"
    merged = merge_envelopes_in_memory(
        members=[
            {"kind": "collect_account", "account_id": a, "sources": {}},
            {"kind": "collect_account", "account_id": b, "sources": {"commitments": _commit_ok(b, 40.0)}},
            {"kind": "collect_account", "account_id": c, "sources": {"commitments": _commit_ok(c, 70.0)}},
        ],
        payer=None,
    )
    per = merged["commitments"]["data"]["per_account_series"]
    assert set(per) == {b, c}
    assert per[b]["series"]["SP coverage %"] == [40.0]
    assert per[c]["series"]["SP coverage %"] == [70.0]


def test_single_ok_commitments_member_is_labelled_with_its_own_account() -> None:
    a, b = "111111111111", "222222222222"
    merged = merge_envelopes_in_memory(
        members=[
            {"kind": "collect_account", "account_id": a, "sources": {}},
            {"kind": "collect_account", "account_id": b, "sources": {"commitments": _commit_ok(b, 55.0)}},
        ],
        payer=None,
    )
    assert set(merged["commitments"]["data"]["per_account_series"]) == {b}


def _cost_months(account_id: str, months: list[str], amount: float) -> dict:
    return {
        "status": "ok",
        "data": {
            "monthly": {"categories": months, "series": {"Total": [amount] * len(months)}},
            "by_service_raw": {"categories": months, "series": {"Amazon EC2": [amount] * len(months)}},
            "by_account_raw": {"categories": months, "series": {account_id: [amount] * len(months)}},
        },
        "per_account": {account_id: "ok"},
    }


def test_cost_merge_is_order_independent_with_different_months() -> None:
    a, b = "111111111111", "222222222222"
    ma = {"kind": "collect_account", "account_id": a,
          "sources": {"cost": _cost_months(a, ["2026-02", "2026-03"], 10.0)}}
    mb = {"kind": "collect_account", "account_id": b,
          "sources": {"cost": _cost_months(b, ["2026-01", "2026-02"], 5.0)}}
    ab = merge_envelopes_in_memory(members=[ma, mb], payer=None)["cost"]["data"]
    ba = merge_envelopes_in_memory(members=[mb, ma], payer=None)["cost"]["data"]
    assert ab["monthly"]["categories"] == ["2026-01", "2026-02", "2026-03"]
    assert ab["monthly"] == ba["monthly"]
    assert ab["by_service_raw"] == ba["by_service_raw"]
    assert ab["monthly"]["series"]["Total"] == [5.0, 15.0, 10.0]


def test_missing_member_is_recorded_as_error_in_per_account_status() -> None:
    a, b = "111111111111", "222222222222"
    merged = merge_envelopes_in_memory(
        members=[
            {"kind": "collect_account", "account_id": a, "sources": {"cost": _cost_ok(1.0, a)}},
            {"kind": "collect_account", "account_id": b, "sources": {}, "load_error": "NoSuchKey"},
        ],
        payer=None,
    )
    per = merged["cost"]["per_account"]
    assert per[a] == "ok"
    assert per[b] == "error"
