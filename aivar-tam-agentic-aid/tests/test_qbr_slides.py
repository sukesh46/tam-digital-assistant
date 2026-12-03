"""QBR v1: posture slides carry real data end to end; catalogue is structured."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation

from agent.llm.authoring import _validate_spec, fallback_spec_for
from agent.llm.schemas import DeckSpec
from agent.pipeline.reports import slide_catalogue_for
from tests.test_posture_normalise import A, B, _member, _slide
from tests.test_render_spec_fixes import _all_text, _deck, _slide_texts


def _titles(prs) -> list[str]:
    out = []
    for s in prs.slides:
        t = s.shapes.title.text if s.shapes.title is not None else ""
        out.append(t)
    return out


def test_catalogue_entries_are_structured_per_slide() -> None:
    cat = {c["title"]: c for c in slide_catalogue_for("qbr")}
    assert all(c["id"] and c["section"] and c["required_sources"] is not None for c in cat.values())
    assert len({c["id"] for c in cat.values()}) == len(cat)  # ids are unique
    assert cat["Section: Support"]["allowed_visuals"] == ["text"] and cat["Section: Support"]["min_status"] == "any"
    assert cat["EC2 posture"]["allowed_visuals"] == ["table", "text"]
    assert "chart" in cat["Monthly spend"]["allowed_visuals"]
    assert cat["Appendix: full inventory"]["appendix_of"] == "EC2 inventory"
    assert "appendix_of" not in cat["EC2 posture"]


def test_chart_type_on_a_table_only_slide_is_rejected() -> None:
    data = _slide([_member(A), _member(B)])
    spec = fallback_spec_for("qbr", data).model_dump()
    for s in spec["slides"]:
        if s["title"] == "EC2 posture":
            s["type"] = "chart"
    errs = _validate_spec(DeckSpec.model_validate(spec), slide_data=data, catalogue=list(slide_catalogue_for("qbr")))
    assert any("EC2 posture" in e or "type 'chart'" in e for e in errs)


def test_posture_slides_render_real_tables_and_on_topic_facts(tmp_path: Path) -> None:
    data = _slide([_member(A), _member(B)])
    spec = fallback_spec_for("qbr", data).model_dump()
    prs = _deck(tmp_path, spec, data)
    by_title = {t: s for t, s in zip(_titles(prs), prs.slides)}

    ec2 = _slide_texts(by_title["EC2 posture"])
    assert A in ec2 and B in ec2 and "IMDSv1 allowed" in ec2       # per-account table
    assert "Graviton" in ec2                                        # cites the on-topic fact

    eks = _slide_texts(by_title["EKS clusters"])
    assert "open to internet" in eks and "1.30" in eks

    net = _slide_texts(by_title["Network findings"])
    assert "NAT gateways" in net and "{{" not in _all_text(prs)


def test_network_slide_says_so_when_the_role_lacks_network_actions(tmp_path: Path) -> None:
    data = _slide([_member(A, deny_network=True)])
    spec = fallback_spec_for("qbr", data).model_dump()
    prs = _deck(tmp_path, spec, data)
    by_title = {t: s for t, s in zip(_titles(prs), prs.slides)}
    text = _slide_texts(by_title["Network findings"])
    assert "not collected" in text.lower() or "read-only role" in text.lower()
    assert "NAT gateways" not in text  # no fabricated zeros
