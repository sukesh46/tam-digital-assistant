"""Deterministic normalisation to slide_data.json."""

from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.normalise.canonical import build_canonical
from agent.pipeline.normalise.collation import merge_envelopes_in_memory
from agent.pipeline.normalise.facts import Fact, guard_insight_list, validate_insight_numbers
from agent.pipeline.normalise.profile import Profile, build_profile
from agent.pipeline.normalise.schema import SlideData
from agent.pipeline.normalise.slide_data import build_slide_data_v2

__all__ = [
    "SlideData",
    "build_slide_data",
    "build_slide_data_v2",
    "build_canonical",
    "merge_envelopes_in_memory",
    "Fact",
    "validate_insight_numbers",
    "guard_insight_list",
    "Profile",
    "build_profile",
]
