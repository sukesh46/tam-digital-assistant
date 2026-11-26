"""Phase 4 — session factory cache + assume-role kwargs (TDD; no live AWS)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from agent.pipeline import session_factory as sf


def setup_function() -> None:
    sf.clear_cache()


def test_cache_reuses_session_before_expiry() -> None:
    fake_sess = object()
    with patch.object(sf, "_assume", return_value=fake_sess) as assume:
        a = sf.get_session_for("111122223333", "tam-test")
        b = sf.get_session_for("111122223333", "tam-test")
        assert a is b is fake_sess
        assert assume.call_count == 1


def test_cache_expires() -> None:
    s1, s2 = object(), object()
    with patch.object(sf, "_assume", side_effect=[s1, s2]):
        with patch.object(sf.time, "time", side_effect=[1000.0, 1001.0, 5000.0, 5001.0]):
            a = sf.get_session_for("111122223333", "tam-test")
            b = sf.get_session_for("111122223333", "tam-test")
            assert a is b
            c = sf.get_session_for("111122223333", "tam-test")
            assert c is s2


def test_assume_passes_external_id_only_when_set() -> None:
    creds = {
        "AccessKeyId": "ASIATEST",
        "SecretAccessKey": "secret",
        "SessionToken": "token",
    }
    sts = MagicMock()
    sts.assume_role.return_value = {"Credentials": creds}
    with patch("boto3.client", return_value=sts):
        with patch("boto3.Session") as sess_cls:
            sf._assume(
                "arn:aws:iam::111122223333:role/r",
                "tam-x",
                external_id=None,
                region="ap-south-1",
            )
            kwargs = sts.assume_role.call_args.kwargs
            assert "ExternalId" not in kwargs
            sf._assume(
                "arn:aws:iam::111122223333:role/r",
                "tam-x",
                external_id="abc",
                region="ap-south-1",
            )
            kwargs2 = sts.assume_role.call_args.kwargs
            assert kwargs2["ExternalId"] == "abc"
            assert sess_cls.called
