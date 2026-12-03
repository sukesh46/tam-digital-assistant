"""Phase 1 — enabled_regions scans every Region in stable order (D3)."""

from __future__ import annotations

from datetime import date

from agent.pipeline.collectors.regions import (
    enabled_regions,
    prioritise_regions,
    region_hints,
)


class _FakeEC2:
    def __init__(self, regions: list[dict]) -> None:
        self._regions = regions
        self.calls = 0

    def describe_regions(self, **kwargs):  # noqa: ANN003
        self.calls += 1
        assert kwargs.get("AllRegions") is False
        return {"Regions": list(self._regions)}


class _FakeSession:
    def __init__(self, regions: list[dict]) -> None:
        self.ec2 = _FakeEC2(regions)

    def client(self, service: str, region_name: str | None = None):  # noqa: ARG002
        assert service == "ec2"
        return self.ec2


def test_enabled_regions_all_seven_sorted_stable() -> None:
    shuffled = [
        {"RegionName": "eu-west-1", "OptInStatus": "opt-in-not-required"},
        {"RegionName": "ap-south-1", "OptInStatus": "opt-in-not-required"},
        {"RegionName": "us-west-2", "OptInStatus": "opted-in"},
        {"RegionName": "us-east-1", "OptInStatus": "opt-in-not-required"},
        {"RegionName": "eu-central-1", "OptInStatus": "opt-in-not-required"},
        {"RegionName": "ap-northeast-1", "OptInStatus": "opt-in-not-required"},
        {"RegionName": "sa-east-1", "OptInStatus": "opted-in"},
    ]
    session = _FakeSession(shuffled)
    first = enabled_regions(session, home_region="us-east-1")
    second = enabled_regions(session, home_region="us-east-1")
    assert len(first) == 7
    assert first == sorted(first)
    assert first == second
    assert "eu-west-1" in first
    assert "sa-east-1" in first


def test_enabled_regions_filters_not_opted_in() -> None:
    regions = [
        {"RegionName": "us-east-1", "OptInStatus": "opt-in-not-required"},
        {"RegionName": "af-south-1", "OptInStatus": "not-opted-in"},
    ]
    got = enabled_regions(_FakeSession(regions), home_region="us-east-1")
    assert got == ["us-east-1"]


def test_prioritise_regions_hints_first_without_excluding() -> None:
    enabled = ["ap-south-1", "eu-west-1", "us-east-1", "us-west-2"]
    hints = ["us-west-2", "eu-west-1", "ghost-region"]
    ordered = prioritise_regions(enabled, hints)
    assert ordered[:2] == ["us-west-2", "eu-west-1"]
    assert set(ordered) == set(enabled)


def test_region_hints_failure_is_empty() -> None:
    class Boom:
        def get_dimension_values(self, **_kwargs):  # noqa: ANN003
            raise RuntimeError("boom")

    assert region_hints(Boom(), start=date(2026, 1, 1), end=date(2026, 2, 1)) == []
