"""Phase 3 — Cost Explorer collector with a fake client (TDD)."""

from __future__ import annotations

from datetime import date

from agent.pipeline.collectors.cost_explorer import collect_cost


class _FakeCE:
    def __init__(self) -> None:
        self.calls = 0

    def can_paginate(self, _op: str) -> bool:
        return False

    def get_cost_and_usage(self, **kwargs):  # noqa: ANN003
        self.calls += 1
        grouped = bool(kwargs.get("GroupBy"))
        if grouped and kwargs["GroupBy"][0]["Key"] == "SERVICE":
            return {
                "ResultsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-09-01", "End": "2026-10-01"},
                        "Groups": [
                            {
                                "Keys": ["Amazon Elastic Compute Cloud - Compute"],
                                "Metrics": {"AmortizedCost": {"Amount": "12.5"}},
                            }
                        ],
                    }
                ]
            }
        if grouped:
            return {
                "ResultsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-09-01", "End": "2026-10-01"},
                        "Groups": [
                            {
                                "Keys": ["111122223333"],
                                "Metrics": {"AmortizedCost": {"Amount": "12.5"}},
                            }
                        ],
                    }
                ]
            }
        return {
            "ResultsByTime": [
                {
                    "TimePeriod": {"Start": "2026-09-01", "End": "2026-10-01"},
                    "Total": {"AmortizedCost": {"Amount": "12.5"}},
                }
            ]
        }


def test_collect_cost_ok_with_fake_client() -> None:
    fake = _FakeCE()
    result = collect_cost(
        client_factory=lambda: fake,
        account_ids=["111122223333"],
        start=date(2026, 9, 1),
        end=date(2026, 10, 1),
    )
    assert result.status == "ok"
    assert result.data is not None
    assert result.data["monthly"]["series"]["Total"] == [12.5]
    assert fake.calls == 3
