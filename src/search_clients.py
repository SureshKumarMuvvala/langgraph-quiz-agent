"""Thin wrappers for YouTube Data API v3 and Tavily search.

This module is the ONLY place the app touches an external search API, so tests
mock exactly two functions (`youtube_search`, `article_search`) and never hit the
network or need real API keys. Each wrapper loads .env, reads its required key,
and raises a clear RuntimeError naming the missing env var when the key is absent.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

# Videos/articles must be reasonably current: only surface results published
# within this window (two years) before today.
_RECENCY_YEARS = 2


def _require_env(var: str) -> str:
    """Return the value of env var `var`, or raise a clear RuntimeError.

    Loads .env first so callers don't have to. The error names the exact missing
    variable so a misconfigured environment is obvious.
    """
    load_dotenv()
    value = os.getenv(var)
    if not value:
        raise RuntimeError(
            f"Missing required environment variable {var}. "
            f"Set it in your .env file (see .env.example)."
        )
    return value


def _published_after() -> str:
    """RFC 3339 timestamp for `_RECENCY_YEARS` before now (UTC), for the API."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=365 * _RECENCY_YEARS)
    return cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")


def youtube_search(query: str, max_results: int = 5) -> list[dict]:
    """Search YouTube for medium-length, relevant, recent videos on `query`.

    Uses YouTube Data API v3 (search.list, type=video, order=relevance,
    videoDuration=medium, publishedAfter two years ago). Returns a list of dicts
    with keys: title, url, channel, published_at.

    Raises:
        RuntimeError: if YOUTUBE_API_KEY is not set.
    """
    api_key = _require_env("YOUTUBE_API_KEY")

    # Imported lazily so tests that mock this function never require the package.
    from googleapiclient.discovery import build

    youtube = build("youtube", "v3", developerKey=api_key)
    response = (
        youtube.search()
        .list(
            q=query,
            part="snippet",
            type="video",
            order="relevance",
            videoDuration="medium",
            publishedAfter=_published_after(),
            maxResults=max_results,
        )
        .execute()
    )

    results: list[dict] = []
    for item in response.get("items", []):
        video_id = item.get("id", {}).get("videoId")
        snippet = item.get("snippet", {})
        if not video_id:
            continue
        results.append(
            {
                "title": snippet.get("title", ""),
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "channel": snippet.get("channelTitle", ""),
                "published_at": snippet.get("publishedAt", ""),
            }
        )
    return results


def article_search(query: str, max_results: int = 5) -> list[dict]:
    """Search the web for articles on `query` via Tavily.

    Returns a list of dicts with keys: title, url, snippet.

    Raises:
        RuntimeError: if TAVILY_API_KEY is not set.
    """
    api_key = _require_env("TAVILY_API_KEY")

    # Imported lazily so tests that mock this function never require the package.
    from tavily import TavilyClient

    client = TavilyClient(api_key=api_key)
    response = client.search(query=query, max_results=max_results)

    results: list[dict] = []
    for item in response.get("results", []):
        url = item.get("url")
        if not url:
            continue
        results.append(
            {
                "title": item.get("title", ""),
                "url": url,
                "snippet": item.get("content", ""),
            }
        )
    return results
