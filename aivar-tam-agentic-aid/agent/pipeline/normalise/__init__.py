"""Deterministic normalisation to slide_data.json."""

from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.normalise.schema import SlideData

__all__ = ["SlideData", "build_slide_data"]
