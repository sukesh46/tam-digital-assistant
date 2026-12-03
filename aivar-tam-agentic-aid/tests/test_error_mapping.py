"""Phase 3 — collector error mapping (TDD; no live AWS)."""

from __future__ import annotations

from botocore.exceptions import ClientError

from agent.pipeline.collectors.base import Result, classify_client_error, guarded
from agent.pipeline.collectors import reasons


def _ce(code: str, message: str) -> ClientError:
    return ClientError(
        {"Error": {"Code": code, "Message": message}},
        "GetCostAndUsage",
    )


def test_access_denied_not_enabled_is_insufficient() -> None:
    status, reason, how = classify_client_error(
        _ce("AccessDeniedException", "Cost Explorer is not enabled for this account"),
        source_key="cost",
    )
    assert status == "insufficient"
    assert reason == reasons.COST_EXPLORER
    assert "enable" in how.lower() or "Cost Explorer" in how


def test_access_denied_plain_is_denied() -> None:
    status, reason, how = classify_client_error(
        _ce("AccessDeniedException", "User is not authorized to perform ce:GetCostAndUsage"),
        source_key="cost",
    )
    assert status == "denied"
    assert reason == reasons.DENIED
    assert how == reasons.DENIED_HOW


def test_subscription_required_support() -> None:
    status, reason, how = classify_client_error(
        _ce("SubscriptionRequiredException", "Amazon Web Services Premium Support Subscription is required"),
        source_key="support",
    )
    assert status == "insufficient"
    assert reason == reasons.SUPPORT
    assert how == reasons.SUPPORT_HOW


def test_subscription_required_trusted_advisor() -> None:
    status, reason, how = classify_client_error(
        _ce("SubscriptionRequiredException", "subscription required"),
        source_key="trusted_advisor",
    )
    assert status == "insufficient"
    assert reason == reasons.TRUSTED_ADVISOR


def test_data_unavailable_is_insufficient() -> None:
    status, reason, *_ = classify_client_error(
        _ce("DataUnavailableException", "Data is unavailable"),
        source_key="commitments",
    )
    assert status == "insufficient"


def test_organizations_not_in_use_is_insufficient() -> None:
    status, *_ = classify_client_error(
        _ce("AWSOrganizationsNotInUseException", "AWS Organizations is not in use"),
        source_key="cost",
    )
    assert status == "insufficient"


def test_opt_in_required_maps_insufficient() -> None:
    status, *_ = classify_client_error(
        _ce("OptInRequired", "The AWS Access Key Id needs a subscription"),
        source_key="inventory",
    )
    assert status == "insufficient"


def test_throttling_exhausted_is_error() -> None:
    status, reason, how = classify_client_error(
        _ce("ThrottlingException", "Rate exceeded"),
        source_key="cost",
        retries_exhausted=True,
    )
    assert status == "error"
    assert reason == reasons.ERROR
    assert how == reasons.ERROR_HOW


def test_limit_exceeded_exception_is_throttle() -> None:
    status, reason, how = classify_client_error(
        _ce("LimitExceededException", "Rate exceeded"),
        source_key="cost",
    )
    assert status == "error"
    assert reason == reasons.ERROR


def test_request_limit_exceeded_is_throttle() -> None:
    status, *_ = classify_client_error(
        _ce("RequestLimitExceeded", "Request limit exceeded."),
        source_key="inventory",
    )
    assert status == "error"


def test_unknown_is_error() -> None:
    status, reason, how = classify_client_error(
        _ce("InternalError", "boom"),
        source_key="cost",
    )
    assert status == "error"
    assert reason == reasons.ERROR


def test_guarded_never_raises_and_maps() -> None:
    def boom() -> dict:
        raise _ce("AccessDeniedException", "not enrolled in Cost Optimization Hub")

    result = guarded("optimization", reasons.OPTIMIZATION_HOW, boom)
    assert isinstance(result, Result)
    assert result.status == "insufficient"
    assert result.reason == reasons.OPTIMIZATION
    assert result.data is None


def test_guarded_ok_returns_data() -> None:
    result = guarded("cost", reasons.COST_EXPLORER_HOW, lambda: {"total": 1.0})
    assert result.status == "ok"
    assert result.data == {"total": 1.0}
