"""Thin wrapper around ChatAnthropic so LLM calls are mockable in tests.

`generate_structured` is the ONLY place the app talks to the Anthropic API, so a
test can monkeypatch this one function (or the module attribute) and never touch
the network or need an API key. Model construction is isolated in `get_llm`.
"""

from __future__ import annotations

from typing import TypeVar

from dotenv import load_dotenv
from langchain_anthropic import ChatAnthropic
from pydantic import BaseModel

# Generation/ranking model per project rules. temperature=0.7 keeps generated
# quizzes varied run-to-run (questions are regenerated fresh every attempt).
_MODEL = "claude-sonnet-4-6"

T = TypeVar("T", bound=BaseModel)


def get_llm() -> ChatAnthropic:
    """Construct the Claude chat model used for generation and ranking.

    Loads .env (for ANTHROPIC_API_KEY) on the way so callers don't have to.
    """
    load_dotenv()
    return ChatAnthropic(model=_MODEL, temperature=0.7)


def generate_structured(prompt: str, schema: type[T]) -> T:
    """Call Claude once and return a validated instance of `schema`.

    Uses `.with_structured_output(schema)` so the model must fill the Pydantic
    schema — we never parse free text. This is the single network seam: tests
    monkeypatch `src.llm.generate_structured` to return canned objects.
    """
    structured = get_llm().with_structured_output(schema)
    return structured.invoke(prompt)


def generate_text(prompt: str) -> str:
    """Call Claude once and return its reply as plain text.

    Used for free-form prose (e.g. the gap summary) where no schema applies.
    Like `generate_structured`, this is a mockable network seam: tests
    monkeypatch `src.llm.generate_text` to return canned strings.
    """
    response = get_llm().invoke(prompt)
    # ChatAnthropic returns an AIMessage; `.content` is normally a str but can be
    # a list of content blocks — coalesce to a single stripped string either way.
    content = response.content
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return content.strip()
