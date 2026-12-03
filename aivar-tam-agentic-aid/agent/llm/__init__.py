"""Public LLM API — the only package allowed to talk to a model."""

from agent.llm.authoring import author_deck_spec, fallback_spec_for
from agent.llm.client import extract_chat_completion_text, generate_fenced_python
from agent.llm.fake import FakeGateway
from agent.llm.gateway import HttpLLMGateway, LLMGateway, complete_json, complete_text
from agent.llm.models import ModelRole
from agent.llm.schemas import DeckSpec, parse_deck_spec_json

__all__ = [
    "LLMGateway",
    "HttpLLMGateway",
    "ModelRole",
    "DeckSpec",
    "FakeGateway",
    "complete_text",
    "complete_json",
    "generate_fenced_python",
    "extract_chat_completion_text",
    "author_deck_spec",
    "fallback_spec_for",
    "parse_deck_spec_json",
]
