"""Phase 1 — declarative AWS API contracts vs botocore models (offline)."""

from __future__ import annotations

from botocore.session import Session

from agent.pipeline.collectors import commitments, contracts
from agent.pipeline.collectors.contracts import CONTRACTS, ApiCallContract


def _resolve_path(shape, path: str) -> None:
    """Walk a botocore shape for a dotted path; list members use ``[].``."""
    parts = path.split(".")
    current = shape
    i = 0
    while i < len(parts):
        part = parts[i]
        if part == "[]":
            assert current.type_name == "list", f"expected list at {path}"
            current = current.member
            i += 1
            continue
        assert current.type_name == "structure", f"expected structure for {part} in {path}"
        assert part in current.members, f"missing member {part!r} in path {path}"
        current = current.members[part]
        i += 1


def _assert_contract(contract: ApiCallContract) -> None:
    session = Session()
    model = session.get_service_model(contract.service)
    op = model.operation_model(contract.operation)
    assert op.input_shape is not None, contract.id
    assert op.output_shape is not None, contract.id

    for param in contract.request_params:
        assert param in op.input_shape.members, (
            f"{contract.id}: request param {param!r} not in input shape"
        )

    for path in contract.response_paths:
        _resolve_path(op.output_shape, path)

    if contract.token_in:
        assert contract.token_in in op.input_shape.members, contract.id
    if contract.token_out:
        assert contract.token_out in op.output_shape.members, contract.id

    # Pagination: when botocore ships a paginator, token names must match.
    try:
        paginator_model = session.get_paginator_model(contract.service)
        cfg = paginator_model.get_paginator(contract.operation)
    except ValueError:
        cfg = None
    if cfg is not None:
        if contract.token_in:
            assert cfg["input_token"] == contract.token_in or (
                isinstance(cfg["input_token"], list)
                and contract.token_in in cfg["input_token"]
            ), contract.id
        if contract.token_out:
            assert cfg["output_token"] == contract.token_out or (
                isinstance(cfg["output_token"], list)
                and contract.token_out in cfg["output_token"]
            ), contract.id
        if contract.result_key:
            rk = cfg["result_key"]
            if isinstance(rk, list):
                assert contract.result_key in rk, contract.id
            else:
                assert rk == contract.result_key, contract.id


def test_all_contracts_match_botocore() -> None:
    assert CONTRACTS, "registry must not be empty"
    for contract in CONTRACTS:
        _assert_contract(contract)


def test_commitments_imports_sp_keys_from_registry() -> None:
    """Collectors must use the registry — guards D1 from regressing via a stale copy."""
    src = open(commitments.__file__, encoding="utf-8").read()
    assert "CoveragesByTime" not in src
    assert "CE_SP_COVERAGE_RESULT" in src or "contracts" in src
    assert contracts.CE_SP_COVERAGE_RESULT == "SavingsPlansCoverages"
    assert contracts.CE_SP_UTIL_RESULT == "SavingsPlansUtilizationsByTime"
    assert contracts.CE_SP_COVERAGE_TOKEN_OUT == "NextToken"
    # Wrong keys that caused D1 must not be what the registry claims.
    assert contracts.CE_SP_COVERAGE_RESULT != "CoveragesByTime"
    assert contracts.CE_SP_UTIL_RESULT != "UtilizationsByTime"


def test_sp_coverage_contract_rejects_legacy_keys() -> None:
    """Pin the failure mode that D1 exhibited before the fix."""
    session = Session()
    out = session.get_service_model("ce").operation_model(
        "GetSavingsPlansCoverage"
    ).output_shape
    assert "CoveragesByTime" not in out.members
    assert "SavingsPlansCoverages" in out.members
    assert "NextToken" in out.members
    assert "NextPageToken" not in out.members
