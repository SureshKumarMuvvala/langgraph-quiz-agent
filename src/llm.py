"""Provider-agnostic LLM wrapper so LLM calls are mockable in tests.

The app supports two chat providers — Anthropic Claude and OpenAI — selectable
without touching any node code. Nodes only ever call `generate_structured`,
`generate_text`, or `get_llm` here; they must NEVER import ChatAnthropic /
ChatOpenAI directly. This module is the single seam a test can monkeypatch (the
`generate_*` functions, or the ChatAnthropic/ChatOpenAI classes) so tests never
touch the network and never need an API key.

Provider is resolved by `resolve_provider()` with this precedence (highest
wins): explicit argument / `set_provider()` override -> LLM_PROVIDER env var ->
`llm.provider` in topics.yaml -> the "anthropic" default.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

import yaml
from dotenv import load_dotenv
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

# Valid provider names and, per provider, the generation/ranking model plus the
# env var that must hold its API key. temperature=0.7 keeps generated quizzes
# varied run-to-run (questions are regenerated fresh every attempt).
VALID_PROVIDERS = ("anthropic", "openai")
_PROVIDER_MODELS = {
    "anthropic": "claude-sonnet-4-6",
    "openai": "gpt-4o-mini",
}
_PROVIDER_KEY_VARS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
}

T = TypeVar("T", bound=BaseModel)

# Runtime override set via set_provider(); None means "not overridden".
_override: str | None = None


def _validate_provider(name: str) -> str:
    """Return `name` if it is a valid provider, else raise ValueError."""
    if name not in VALID_PROVIDERS:
        raise ValueError(
            f"Unknown LLM provider {name!r}. Valid options: "
            f"{', '.join(VALID_PROVIDERS)}."
        )
    return name


def set_provider(name: str | None) -> None:
    """Set (or clear) the runtime provider override — the highest precedence.

    Called by main.py for the `--provider` flag before the graph runs. Passing
    None clears the override. An invalid name raises ValueError immediately.
    """
    global _override
    if name is not None:
        _validate_provider(name)
    _override = name


def _provider_from_yaml(path: str = "topics.yaml") -> str | None:
    """Read `llm.provider` from topics.yaml, or None if unset/unreadable.

    Kept deliberately lightweight and independent of config.load_config so
    provider resolution never depends on the full quiz-config being valid.
    """
    p = Path(path)
    if not p.is_file():
        return None
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return None
    if isinstance(raw, dict):
        block = raw.get("llm")
        if isinstance(block, dict):
            provider = block.get("provider")
            if provider is not None:
                return _validate_provider(provider)
    return None


def resolve_provider(provider: str | None = None) -> str:
    """Resolve the active provider name by precedence (highest wins).

    1. `provider` argument, or the `set_provider()` runtime override
    2. the LLM_PROVIDER environment variable
    3. `llm.provider` in topics.yaml
    4. the "anthropic" fallback

    Raises:
        ValueError: if a chosen value is not in VALID_PROVIDERS.
    """
    if provider is not None:
        return _validate_provider(provider)
    if _override is not None:
        return _validate_provider(_override)
    env = os.getenv("LLM_PROVIDER")
    if env:
        return _validate_provider(env)
    from_yaml = _provider_from_yaml()
    if from_yaml is not None:
        return from_yaml
    return "anthropic"


def provider_model(provider: str | None = None) -> str:
    """Return the model id used for the resolved provider (for display/logging)."""
    return _PROVIDER_MODELS[resolve_provider(provider)]


def missing_key_message(provider: str | None = None) -> str | None:
    """Friendly "missing API key" message for the resolved provider, or None.

    Same text ``get_llm`` would raise, but returned rather than raised so a UI
    can show a compact, non-fatal warning without constructing the model. Loads
    .env first, then checks only the SELECTED provider's key var. Returns None
    when the key is present.
    """
    load_dotenv()
    name = resolve_provider(provider)
    key_var = _PROVIDER_KEY_VARS[name]
    if os.getenv(key_var):
        return None
    return (
        f"Missing API key for LLM provider '{name}': set {key_var} in "
        f"your .env (only the selected provider's key is required)."
    )


def get_llm() -> ChatAnthropic | ChatOpenAI:
    """Construct the chat model for the resolved provider.

    Loads .env (for the API key) so callers don't have to. Only the SELECTED
    provider's key is required — the other provider's key may be unset.

    Raises:
        RuntimeError: if the selected provider's API-key env var is unset,
            naming the exact variable to set.
    """
    message = missing_key_message()
    if message:
        raise RuntimeError(message)
    name = resolve_provider()
    model = _PROVIDER_MODELS[name]
    if name == "anthropic":
        return ChatAnthropic(model=model, temperature=0.7)
    return ChatOpenAI(model=model, temperature=0.7)


def generate_structured(prompt: str, schema: type[T]) -> T:
    """Call the selected LLM once and return a validated instance of `schema`.

    Uses `.with_structured_output(schema)` so the model must fill the Pydantic
    schema — we never parse free text. This works identically for both
    providers because LangChain normalizes each provider's tool-calling into the
    same structured-output interface. This is the single network seam: tests
    monkeypatch `src.llm.generate_structured` to return canned objects.
    """
    structured = get_llm().with_structured_output(schema)
    return structured.invoke(prompt)


def generate_text(prompt: str) -> str:
    """Call the selected LLM once and return its reply as plain text.

    Used for free-form prose (e.g. the gap summary) where no schema applies.
    Like `generate_structured`, this is a mockable network seam: tests
    monkeypatch `src.llm.generate_text` to return canned strings.
    """
    response = get_llm().invoke(prompt)
    # Chat models return a message whose `.content` is normally a str but can be
    # a list of content blocks — coalesce to a single stripped string either way.
    content = response.content
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return content.strip()
