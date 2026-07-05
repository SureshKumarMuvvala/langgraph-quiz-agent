"""Tests for the recommendation pipeline (search_youtube / search_articles).

Both network seams are mocked offline:
- `src.search_clients.youtube_search` / `article_search` return canned candidates.
- `src.llm.generate_structured` replays a queue of SearchQueries then RankedPicks.

Covered: URL dedupe across queries collapses before ranking; each node returns
exactly num_videos/num_articles items with the right `kind`; every pick's
gap_topic_id is one of the gap topics; hallucinated/non-gap picks are dropped.
"""

from src import llm, search_clients
from src.models import RankedPick, RankedPicks, SearchQueries, SearchQuery
from src.nodes.search_articles import search_articles_node
from src.nodes.search_youtube import search_youtube_node

QUIZ_CONFIG = {"num_videos": 3, "num_articles": 3}

ENABLED = [
    {"id": "interrupts_hitl", "name": "Human-in-the-Loop"},
    {"id": "persistence", "name": "Persistence & Checkpointers"},
    {"id": "streaming", "name": "Streaming"},
]

STATE = {
    "gap_topics": ["interrupts_hitl", "persistence", "streaming"],
    "gap_summary": "Confuses interrupt/resume and checkpointer threads.",
    "enabled_topics": ENABLED,
}


class _FakeLLM:
    """Replays a queue of structured responses for generate_structured."""

    def __init__(self, *responses):
        self._responses = list(responses)
        self.prompts = []

    def __call__(self, prompt, schema):
        self.prompts.append((prompt, schema))
        return self._responses.pop(0)


def _queries(*pairs):
    return SearchQueries(queries=[SearchQuery(gap_topic_id=t, query=q) for t, q in pairs])


def _picks(*triples):
    return RankedPicks(
        picks=[RankedPick(url=u, gap_topic_id=t, why=w) for u, t, w in triples]
    )


def _video(vid, title="V"):
    return {
        "title": title,
        "url": f"https://www.youtube.com/watch?v={vid}",
        "channel": "Chan",
        "published_at": "2025-01-01T00:00:00Z",
    }


def _article(slug, title="A"):
    return {"title": title, "url": f"https://ex.com/{slug}", "snippet": "..."}


# --- dedupe ---------------------------------------------------------------


def test_overlapping_urls_dedupe_before_ranking(monkeypatch):
    # Two queries return an overlapping video (vid "X"); ranking should see it once.
    def fake_search(query, max_results=5):
        return [_video("X"), _video(query[-1:])]  # "X" repeats across both queries

    fake_llm = _FakeLLM(
        _queries(("interrupts_hitl", "q1"), ("persistence", "q2")),
        _picks(
            ("https://www.youtube.com/watch?v=X", "interrupts_hitl", "w"),
            ("https://www.youtube.com/watch?v=1", "persistence", "w"),
            ("https://www.youtube.com/watch?v=2", "streaming", "w"),
        ),
    )
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "youtube_search", fake_search)

    search_youtube_node(STATE, quiz_config=QUIZ_CONFIG)

    # The ranking prompt (2nd LLM call) must list url=X exactly once.
    rank_prompt = fake_llm.prompts[1][0]
    assert rank_prompt.count("watch?v=X") == 1


# --- exactly N, correct kind ---------------------------------------------


def test_exactly_three_videos_with_kind_video(monkeypatch):
    def fake_search(query, max_results=5):
        return [_video("A"), _video("B"), _video("C"), _video("D")]

    fake_llm = _FakeLLM(
        _queries(("interrupts_hitl", "q")),
        _picks(
            ("https://www.youtube.com/watch?v=A", "interrupts_hitl", "w"),
            ("https://www.youtube.com/watch?v=B", "persistence", "w"),
            ("https://www.youtube.com/watch?v=C", "streaming", "w"),
            ("https://www.youtube.com/watch?v=D", "interrupts_hitl", "w"),
        ),
    )
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "youtube_search", fake_search)

    result = search_youtube_node(STATE, quiz_config=QUIZ_CONFIG)
    recs = result["recommendations"]

    assert len(recs) == 3
    assert all(r["kind"] == "video" for r in recs)


def test_exactly_three_articles_with_kind_article(monkeypatch):
    def fake_search(query, max_results=5):
        return [_article("a"), _article("b"), _article("c")]

    fake_llm = _FakeLLM(
        _queries(("persistence", "q")),
        _picks(
            ("https://ex.com/a", "persistence", "w"),
            ("https://ex.com/b", "streaming", "w"),
            ("https://ex.com/c", "interrupts_hitl", "w"),
        ),
    )
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "article_search", fake_search)

    result = search_articles_node(STATE, quiz_config=QUIZ_CONFIG)
    recs = result["recommendations"]

    assert len(recs) == 3
    assert all(r["kind"] == "article" for r in recs)


# --- gap_topic_id validity ------------------------------------------------


def test_every_pick_maps_to_a_gap_topic(monkeypatch):
    def fake_search(query, max_results=5):
        return [_video("A"), _video("B")]

    fake_llm = _FakeLLM(
        _queries(("interrupts_hitl", "q")),
        _picks(
            ("https://www.youtube.com/watch?v=A", "interrupts_hitl", "w"),
            ("https://www.youtube.com/watch?v=B", "persistence", "w"),
        ),
    )
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "youtube_search", fake_search)

    recs = search_youtube_node(STATE, quiz_config=QUIZ_CONFIG)["recommendations"]

    assert recs, "expected at least one recommendation"
    assert all(r["gap_topic_id"] in STATE["gap_topics"] for r in recs)


def test_hallucinated_and_non_gap_picks_are_dropped(monkeypatch):
    def fake_search(query, max_results=5):
        return [_video("A")]

    fake_llm = _FakeLLM(
        _queries(("interrupts_hitl", "q")),
        _picks(
            ("https://www.youtube.com/watch?v=A", "interrupts_hitl", "w"),
            ("https://www.youtube.com/watch?v=GHOST", "interrupts_hitl", "w"),  # not a candidate
            ("https://www.youtube.com/watch?v=A", "not_a_gap", "w"),  # bad topic (also dup)
        ),
    )
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "youtube_search", fake_search)

    recs = search_youtube_node(STATE, quiz_config=QUIZ_CONFIG)["recommendations"]

    assert len(recs) == 1
    assert recs[0]["url"] == "https://www.youtube.com/watch?v=A"
    assert recs[0]["gap_topic_id"] == "interrupts_hitl"


# --- search-backend failures surface, never sink the node silently -------


def test_youtube_failure_records_search_error_and_empty_recs(monkeypatch):
    """A raising youtube_search yields empty recs BUT a structured search_error."""

    def boom(query, max_results=5):
        raise RuntimeError("Missing required environment variable YOUTUBE_API_KEY.")

    fake_llm = _FakeLLM(_queries(("interrupts_hitl", "q")))
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "youtube_search", boom)

    result = search_youtube_node(STATE, quiz_config=QUIZ_CONFIG)

    assert result["recommendations"] == []
    errors = result["search_errors"]
    assert len(errors) == 1
    assert errors[0]["kind"] == "video"
    assert errors[0]["source"] == "youtube"
    assert "YOUTUBE_API_KEY" in errors[0]["message"]
    assert "RuntimeError" in errors[0]["message"]


def test_article_failure_records_search_error_and_empty_recs(monkeypatch):
    """A raising article_search yields empty recs BUT a structured search_error."""

    def boom(query, max_results=5):
        raise RuntimeError("Missing required environment variable TAVILY_API_KEY.")

    fake_llm = _FakeLLM(_queries(("persistence", "q")))
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "article_search", boom)

    result = search_articles_node(STATE, quiz_config=QUIZ_CONFIG)

    assert result["recommendations"] == []
    errors = result["search_errors"]
    assert len(errors) == 1
    assert errors[0]["kind"] == "article"
    assert errors[0]["source"] == "tavily"
    assert "TAVILY_API_KEY" in errors[0]["message"]


def test_successful_search_records_no_search_errors(monkeypatch):
    """A healthy search never adds a search_errors key."""

    def fake_search(query, max_results=5):
        return [_video("A"), _video("B"), _video("C")]

    fake_llm = _FakeLLM(
        _queries(("interrupts_hitl", "q")),
        _picks(
            ("https://www.youtube.com/watch?v=A", "interrupts_hitl", "w"),
            ("https://www.youtube.com/watch?v=B", "persistence", "w"),
            ("https://www.youtube.com/watch?v=C", "streaming", "w"),
        ),
    )
    monkeypatch.setattr(llm, "generate_structured", fake_llm)
    monkeypatch.setattr(search_clients, "youtube_search", fake_search)

    result = search_youtube_node(STATE, quiz_config=QUIZ_CONFIG)

    assert len(result["recommendations"]) == 3
    assert "search_errors" not in result


def test_no_gap_topics_returns_empty_without_calling_llm(monkeypatch):
    called = {"n": 0}

    def fake_llm(prompt, schema):
        called["n"] += 1
        raise AssertionError("LLM should not be called when there are no gaps")

    monkeypatch.setattr(llm, "generate_structured", fake_llm)

    result = search_youtube_node(
        {"gap_topics": [], "gap_summary": "", "enabled_topics": ENABLED},
        quiz_config=QUIZ_CONFIG,
    )
    assert result == {"recommendations": []}
    assert called["n"] == 0
