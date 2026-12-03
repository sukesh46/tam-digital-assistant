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


def test_external_id_mode_reads_ssm(monkeypatch) -> None:
    import importlib

    import config.settings as settings_mod

    monkeypatch.setenv("CROSS_ACCOUNT_MODE", "external_id")
    importlib.reload(settings_mod)
    sf.clear_cache()

    ssm = MagicMock()
    ssm.get_parameter.return_value = {"Parameter": {"Value": "ext-secret"}}
    sts = MagicMock()
    sts.assume_role.return_value = {
        "Credentials": {
            "AccessKeyId": "A",
            "SecretAccessKey": "B",
            "SessionToken": "C",
        }
    }

    def client_factory(service, region_name=None):  # noqa: ANN001
        if service == "ssm":
            return ssm
        if service == "sts":
            return sts
        raise AssertionError(service)

    with patch("boto3.client", side_effect=client_factory):
        with patch("boto3.Session"):
            sf.get_session_for(
                "111122223333",
                "tam-x",
                external_id_param="/aivar-tam-aid/external-id/cust",
                requested_by="Jordan",
            )
    assert ssm.get_parameter.call_args.kwargs["Name"].endswith("cust")
    assert sts.assume_role.call_args.kwargs["ExternalId"] == "ext-secret"
    assert sts.assume_role.call_args.kwargs["RoleSessionName"].startswith("tam-Jordan")
    monkeypatch.delenv("CROSS_ACCOUNT_MODE", raising=False)
    importlib.reload(settings_mod)
