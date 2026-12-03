"""Post-phase-9 audit fixes for the LLM client, guardrails, authoring and digest."""

from __future__ import annotations

import json
import socket
import urllib.error
from email.utils import format_datetime
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from agent.llm.fake import FakeGateway
from agent.pipeline.normalise.facts import Fact
from tests.test_llm_gateway import _reload_settings
from tests.test_llm_spec import _slide_data


# ----------------------------------------------------------------- client ----
def _cfg(monkeypatch, attempts: str = "3"):
    from agent.llm.config import load_llm_config

    settings = _reload_settings(
        monkeypatch,
        MODEL_PROVIDER="gateway",
        LLM_GATEWAY_BASE_URL="https://gw.example",
        LLM_GATEWAY_API_KEY="sk-secret-value",
        LLM_MODEL_AUTHOR="sonnet-5-5-alias",
        LLM_MODEL_LIGHT="haiku-5-5-alias",
        LLM_MAX_ATTEMPTS=attempts,
    )
    return load_llm_config(settings)


class _Resp:
    def __init__(self, body: bytes | Exception) -> None:
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self) -> bytes:
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


_OK = json.dumps({"choices": [{"message": {"content": "fine"}}]}).encode()


def _call(cfg, urlopen, sleeps):
    from agent.llm import client as llm_client

    return llm_client.chat_completions(
        cfg=cfg, model="sonnet-5-5-alias", system="s", user="u",
        sleep=sleeps.append, urlopen=urlopen,
    )


def test_timeout_while_reading_body_is_retried(monkeypatch) -> None:
    cfg = _cfg(monkeypatch)
    seq = [_Resp(TimeoutError("read timed out")), _Resp(_OK)]
    sleeps: list[float] = []
    assert _call(cfg, lambda req, timeout=0: seq.pop(0), sleeps) == "fine"
    assert len(sleeps) == 1


def test_dns_failure_is_not_retried(monkeypatch) -> None:
    cfg = _cfg(monkeypatch)
    calls = {"n": 0}

    def urlopen(req, timeout=0):
        calls["n"] += 1
        raise urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))

    with pytest.raises(RuntimeError):
        _call(cfg, urlopen, [])
    assert calls["n"] == 1


def test_connection_reset_is_retried(monkeypatch) -> None:
    cfg = _cfg(monkeypatch)
    seq: list[Any] = [urllib.error.URLError(ConnectionResetError()), _Resp(_OK)]

    def urlopen(req, timeout=0):
        item = seq.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    assert _call(cfg, urlopen, []) == "fine"


def test_no_sleep_after_final_failed_attempt(monkeypatch) -> None:
    cfg = _cfg(monkeypatch, attempts="3")
    sleeps: list[float] = []

    def urlopen(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 503, "x", hdrs=None, fp=None)

    with pytest.raises(RuntimeError):
        _call(cfg, urlopen, sleeps)
    assert len(sleeps) == 2


def test_retry_after_is_capped_and_http_date_parsed() -> None:
    from agent.llm.retry import backoff_seconds, parse_retry_after

    assert backoff_seconds(0, retry_after=9999) == 30.0
    past = format_datetime(datetime.now(timezone.utc) - timedelta(seconds=60), usegmt=True)
    assert parse_retry_after(past) == 0.0
    future = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=20), usegmt=True)
    assert 10 < parse_retry_after(future) <= 21
    assert parse_retry_after("2.5") == 2.5
    assert parse_retry_after("garbage") is None


# ------------------------------------------------------------- guardrails ----
_FACT = Fact(id="cost.mom_change", text="Spend rose 4.1% month over month.", value=None,
             unit="%", direction="up", source="cost", severity="watch")


def test_invented_number_error_names_the_numbers_not_characters() -> None:
    from agent.llm.guardrails import validate_slide_bullets

    errors = validate_slide_bullets(["Spend jumped 99.9% overnight"], facts=[_FACT])
    assert errors and "99.9" in errors[0]
    assert "'9', '.'" not in errors[0]


def test_title_validation_rejects_numbers_banned_terms_arns_and_account_ids() -> None:
    from agent.llm.guardrails import validate_title

    kw = dict(facts=[_FACT], known_fact_ids={_FACT.id})
    assert validate_title("Spend rose 4.1%", **kw) == []  # number comes from a fact
    for bad in (
        "Spend up 47% in a year",
        "Our " + "cli" + "ents spend more",
        "Review of arn:aws:iam::123456789012:role/x",
        "Account 123456789012 is risky",
        "A03 has the most spend",
        "Cost {{fact:cost.mom_change}}",
    ):
        assert validate_title(bad, **kw), bad


def test_placeholder_case_variants_are_unknown_not_literal_text() -> None:
    from agent.llm.guardrails import validate_slide_bullets

    errors = validate_slide_bullets(["Up {{fact:Cost.mom_change}}"], facts=[_FACT])
    assert any("unknown fact id" in e for e in errors)


def test_account_alias_restore() -> None:
    from agent.llm.digest import AccountAliaser

    al = AccountAliaser(["999999999999", "111111111111"])
    assert al.restore("Review A01 and A02; keep A99 and BA01 intact") == (
        "Review 111111111111 and 999999999999; keep A99 and BA01 intact"
    )


# ---------------------------------------------------------------- digest ----
def test_digest_handles_twelve_digit_numeric_values_without_crashing() -> None:
    from agent.llm.digest import build_digest

    data = _slide_data()
    data["cost"]["data"]["big_bytes"] = 123456789012  # a legitimate 12-digit integer
    digest = build_digest(data, max_chars=200000, account_ids=["111122223333"])
    assert not __import__("re").search(r"\b\d{12}\b", json.dumps(digest, default=str))


def test_author_falls_back_instead_of_crashing_when_digest_fails(monkeypatch) -> None:
    import agent.llm.authoring as authoring

    monkeypatch.setattr(authoring, "build_digest", lambda *a, **k: (_ for _ in ()).throw(AssertionError("x")))
    spec = authoring.author_deck_spec(_slide_data(), report_type="sbr", gateway=FakeGateway())
    assert len(spec.slides) >= 10


# -------------------------------------------------------------- authoring ----
def _fallback(report: str = "sbr") -> dict[str, Any]:
    from agent.llm.authoring import fallback_spec_for

    return fallback_spec_for(report, _slide_data()).model_dump()


def test_spec_missing_a_planned_slide_is_rejected_then_repaired() -> None:
    from agent.llm.authoring import author_deck_spec

    good = _fallback()
    broken = dict(good, slides=good["slides"][:-3])
    gw = FakeGateway(json_responses=[broken, good])
    spec = author_deck_spec(_slide_data(), report_type="sbr", gateway=gw)
    assert len(spec.slides) == len(good["slides"])
    assert len(gw.calls) == 2


def test_unplanned_slide_is_rejected() -> None:
    from agent.llm.authoring import author_deck_spec

    good = _fallback()
    extra = dict(good, slides=good["slides"] + [{"id": "x.invented", "type": "text", "title": "Invented slide",
                                                  "bullets": [], "source_footer": "", "notes_fact_ids": []}])
    gw = FakeGateway(json_responses=[extra, good])
    spec = author_deck_spec(_slide_data(), report_type="sbr", gateway=gw)
    assert "Invented slide" not in [s.title for s in spec.slides]


def test_slides_are_returned_in_plan_order() -> None:
    from agent.llm.authoring import author_deck_spec

    good = _fallback()
    shuffled = dict(good, slides=list(reversed(good["slides"])))
    spec = author_deck_spec(_slide_data(), report_type="sbr", gateway=FakeGateway(json_responses=[shuffled]))
    assert [s.title for s in spec.slides] == [s["title"] for s in good["slides"]]


def test_non_ok_section_must_be_insufficient_even_with_dotless_slide_id() -> None:
    from agent.llm.authoring import _validate_spec
    from agent.llm.schemas import DeckSpec
    from agent.pipeline.reports import slide_catalogue_for

    data = _slide_data()
    data["support"]["status"] = "insufficient"
    cat = list(slide_catalogue_for("sbr"))
    good = _fallback()
    slides = []
    for s in good["slides"]:
        s = dict(s)
        if s["title"] == "Support by category":
            s["id"] = "supportcat"  # no dot: used to skip the check
            s["type"] = "chart"
        slides.append(s)
    errs = _validate_spec(DeckSpec.model_validate(dict(good, slides=slides)), slide_data=data, catalogue=cat)
    assert any("must be insufficient" in e for e in errs)


def test_fact_placeholder_from_another_section_is_rejected() -> None:
    from agent.llm.authoring import _validate_spec
    from agent.llm.schemas import DeckSpec
    from agent.pipeline.reports import slide_catalogue_for

    data = _slide_data()
    cat = list(slide_catalogue_for("sbr"))
    good = _fallback()
    cost_fact = next(f["id"] for f in data["cost"]["facts"])
    slides = []
    for s in good["slides"]:
        s = dict(s)
        if s["title"] == "Support by category":
            s["bullets"] = ["Cost context {{fact:%s}}" % cost_fact]
        slides.append(s)
    errs = _validate_spec(DeckSpec.model_validate(dict(good, slides=slides)), slide_data=data, catalogue=cat)
    assert any("not from this slide's sources" in e for e in errs)


def test_bad_data_ref_is_rejected() -> None:
    from agent.llm.authoring import _validate_spec
    from agent.llm.schemas import DeckSpec
    from agent.pipeline.reports import slide_catalogue_for

    data = _slide_data()
    cat = list(slide_catalogue_for("sbr"))
    good = _fallback()
    slides = []
    for s in good["slides"]:
        s = dict(s)
        if s["title"] == "Monthly spend":
            s["visual"] = {"kind": "line", "data_ref": "nonexistent.series", "options": {}}
        slides.append(s)
    errs = _validate_spec(DeckSpec.model_validate(dict(good, slides=slides)), slide_data=data, catalogue=cat)
    assert any("data_ref" in e for e in errs)


def test_repair_prompt_includes_the_previous_attempt_and_errors() -> None:
    from agent.llm.authoring import author_deck_spec

    good = _fallback()
    bad = dict(good)
    bad["slides"] = [dict(s) for s in good["slides"]]
    bad["slides"][0]["title"] = "Review of 123456789012"
    gw = FakeGateway(json_responses=[bad, good])
    author_deck_spec(_slide_data(), report_type="sbr", gateway=gw)
    repair_user = gw.calls[1].user
    assert "Review of 123456789012" in repair_user  # previous output is included
    assert "title" in repair_user.lower()


def test_aliases_in_bullets_are_restored_to_real_ids_but_titles_stay_clean() -> None:
    from agent.llm.authoring import author_deck_spec

    data = _slide_data()
    good = _fallback()
    aliased = dict(good)
    aliased["slides"] = [dict(s) for s in good["slides"]]
    aliased["slides"][3]["bullets"] = ["A01 carries the highest spend"]
    spec = author_deck_spec(data, report_type="sbr", gateway=FakeGateway(json_responses=[aliased]))
    first_id = sorted({"111122223333", "444455556666"})[0]
    assert spec.slides[3].bullets == [f"{first_id} carries the highest spend"]


# Prompt snapshot: any edit to a prompt file must be deliberate. When you change a
# prompt on purpose, bump LLM_PROMPT_VERSION and update these digests in the same
# change (print them with the snippet in the failure message).
_PROMPT_SHA256_PREFIX = {
    "spec_system.txt": "95bcf94595ca4362",
    "spec_user.txt": "b4fb69f3e0b96bcd",
}


@pytest.mark.parametrize("name", sorted(_PROMPT_SHA256_PREFIX))
def test_prompt_files_match_their_snapshot(name: str) -> None:
    import hashlib
    from pathlib import Path

    import agent.llm.prompts as prompts

    digest = hashlib.sha256((Path(prompts.__file__).parent / name).read_bytes()).hexdigest()[:16]
    assert digest == _PROMPT_SHA256_PREFIX[name], (
        f"{name} changed (now {digest}); bump LLM_PROMPT_VERSION and update the snapshot"
    )
