"""Tests for the search_clients env-var guards.

These exercise only the offline failure path: with the API key absent, each
wrapper must raise a clear RuntimeError naming the exact missing variable — never
attempt a network call. `load_dotenv` is neutralized so a real local .env can't
mask the missing var.
"""

import pytest

from src import search_clients


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch):
    """Stop load_dotenv from repopulating env from a real .env during tests."""
    monkeypatch.setattr(search_clients, "load_dotenv", lambda *a, **k: False)


def test_youtube_search_missing_key_raises_named_error(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="YOUTUBE_API_KEY"):
        search_clients.youtube_search("LangGraph interrupt resume tutorial")


def test_article_search_missing_key_raises_named_error(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="TAVILY_API_KEY"):
        search_clients.article_search("LangGraph checkpointer threads tutorial")
