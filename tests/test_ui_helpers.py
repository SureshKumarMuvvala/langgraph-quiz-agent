"""Unit tests for the pure UI helpers (src/ui_helpers.py) — no Streamlit needed."""

from __future__ import annotations

from src import ui_helpers


def test_completion_stats_counts_only_completed_true():
    config = {
        "topics": [
            {"id": "a", "name": "A", "completed": True},
            {"id": "b", "name": "B", "completed": False},
            {"id": "c", "name": "C", "completed": True},
        ]
    }
    assert ui_helpers.completion_stats(config) == (2, 3)


def test_completion_stats_empty_config():
    assert ui_helpers.completion_stats({}) == (0, 0)


def test_topic_rows_shapes_every_topic():
    config = {"topics": [{"id": "a", "name": "A", "completed": True}]}
    rows = ui_helpers.topic_rows(config)
    assert rows == [{"id": "a", "name": "A", "completed": True}]


def test_topic_groups_splits_and_preserves_order():
    config = {"topics": [
        {"id": "a", "name": "A", "completed": True},
        {"id": "b", "name": "B", "completed": False},
        {"id": "c", "name": "C", "completed": True},
    ]}
    completed, not_covered = ui_helpers.topic_groups(config)
    assert [r["id"] for r in completed] == ["a", "c"]
    assert [r["id"] for r in not_covered] == ["b"]


def test_completed_topic_ids_and_progress_summary():
    config = {"topics": [
        {"id": "overview", "name": "O", "completed": True},
        {"id": "graph_api", "name": "G", "completed": True},
        {"id": "memory", "name": "M", "completed": False},
    ]}
    assert ui_helpers.completed_topic_ids(config) == ["overview", "graph_api"]
    summary = ui_helpers.progress_summary(config)
    assert "2/3 topics completed" in summary
    assert "overview, graph_api" in summary


def test_progress_summary_no_completed_topics():
    config = {"topics": [{"id": "a", "name": "A", "completed": False}]}
    summary = ui_helpers.progress_summary(config)
    assert "0/1" in summary and "none yet" in summary


def test_completion_percent_rounds_and_guards_empty():
    assert ui_helpers.completion_percent({"topics": [
        {"id": "a", "name": "A", "completed": True},
        {"id": "b", "name": "B", "completed": False},
        {"id": "c", "name": "C", "completed": False},
    ]}) == 33
    assert ui_helpers.completion_percent({}) == 0


def test_latest_score_returns_last_or_none():
    assert ui_helpers.latest_score([]) is None
    attempts = [{"score": 0.5}, {"score": 0.9}]
    assert ui_helpers.latest_score(attempts) == 0.9


def test_split_code_segments_separates_fenced_code():
    text = "Given this code:\n```python\nx = 1\n```\nWhat is x?"
    segments = ui_helpers.split_code_segments(text)
    assert segments == [
        ("text", "Given this code:"),
        ("code", "x = 1"),
        ("text", "What is x?"),
    ]


def test_split_code_segments_plain_text_is_one_text_segment():
    assert ui_helpers.split_code_segments("just a question") == [
        ("text", "just a question")
    ]


def test_split_code_segments_empty():
    assert ui_helpers.split_code_segments("") == [("text", "")]


def test_answered_and_all_answered():
    answers = {0: 1, 1: 0, 2: None}
    assert ui_helpers.answered_count(answers) == 2
    assert not ui_helpers.all_answered(answers, 3)
    assert ui_helpers.all_answered({0: 1, 1: 0, 2: 3}, 3)
    # Zero total is never "all answered".
    assert not ui_helpers.all_answered({}, 0)


def test_answers_to_list_defaults_missing_to_zero():
    assert ui_helpers.answers_to_list({0: 2, 2: 3}, 4) == [2, 0, 3, 0]


def test_split_recommendations_partitions_by_kind():
    recs = [
        {"kind": "video", "title": "V1"},
        {"kind": "article", "title": "A1"},
        {"kind": "video", "title": "V2"},
    ]
    videos, articles = ui_helpers.split_recommendations(recs)
    assert [v["title"] for v in videos] == ["V1", "V2"]
    assert [a["title"] for a in articles] == ["A1"]


def test_recommendation_notice_names_backend_and_key_on_failure():
    errors = [
        {"kind": "video", "source": "youtube", "message": "RuntimeError: no key"}
    ]
    msg = ui_helpers.recommendation_notice("video", errors)
    assert "YouTube search failed" in msg
    assert "RuntimeError: no key" in msg
    assert "YOUTUBE_API_KEY" in msg


def test_recommendation_notice_article_maps_to_tavily_key():
    errors = [{"kind": "article", "source": "tavily", "message": "boom"}]
    msg = ui_helpers.recommendation_notice("article", errors)
    assert "Tavily search failed" in msg
    assert "TAVILY_API_KEY" in msg


def test_recommendation_notice_generic_when_no_matching_error():
    # An error for the OTHER kind must not be attributed to this one.
    errors = [{"kind": "article", "source": "tavily", "message": "boom"}]
    assert ui_helpers.recommendation_notice("video", errors) == (
        "No recommendations could be generated for this attempt."
    )
    assert ui_helpers.recommendation_notice("video", []) == (
        "No recommendations could be generated for this attempt."
    )


def test_per_topic_rows_orders_names_and_flags_gaps():
    enabled = [{"id": "a", "name": "Topic A"}, {"id": "b", "name": "Topic B"}]
    accuracy = {"b": 0.2, "a": 1.0}
    rows = ui_helpers.per_topic_rows(accuracy, enabled, ["b"])
    assert [r["topic_id"] for r in rows] == ["a", "b"]  # enabled order, not dict order
    assert rows[0] == {"topic_id": "a", "name": "Topic A", "accuracy": 1.0, "is_gap": False}
    assert rows[1]["is_gap"] is True


def test_history_rows_and_scores():
    attempts = [
        {"attempt_number": 1, "timestamp": "2026-01-01T10:00:00.1", "score": 0.5,
         "passed": False, "gap_topics": ["b"]},
        {"attempt_number": 2, "timestamp": "2026-01-02T10:00:00", "score": 0.9,
         "passed": True, "gap_topics": []},
    ]
    rows = ui_helpers.history_rows(attempts)
    assert rows[0]["Result"] == "FAIL" and rows[0]["Score"] == "50%"
    assert rows[0]["Gap topics"] == "b"
    assert rows[1]["Result"] == "PASS" and rows[1]["Gap topics"] == "—"
    assert rows[0]["Date"] == "2026-01-01T10:00:00"  # trimmed to 19 chars
    assert ui_helpers.history_scores(attempts) == [0.5, 0.9]


def test_accuracy_band_thresholds():
    # Below the 60% gap mark -> danger; 60-69% -> warning; >=70% pass -> success.
    assert ui_helpers.accuracy_band(0.0) == "danger"
    assert ui_helpers.accuracy_band(0.59) == "danger"
    assert ui_helpers.accuracy_band(0.60) == "warning"
    assert ui_helpers.accuracy_band(0.69) == "warning"
    assert ui_helpers.accuracy_band(0.70) == "success"
    assert ui_helpers.accuracy_band(1.0) == "success"


def test_youtube_id_watch_form_with_and_without_params():
    assert ui_helpers.youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    # Extra query params must not confuse the v= extraction.
    assert (
        ui_helpers.youtube_id("https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s&list=PL")
        == "dQw4w9WgXcQ"
    )


def test_youtube_id_short_and_embed_forms():
    assert ui_helpers.youtube_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert ui_helpers.youtube_id("https://youtu.be/dQw4w9WgXcQ?si=abc") == "dQw4w9WgXcQ"
    assert ui_helpers.youtube_id("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_youtube_id_invalid_returns_none():
    assert ui_helpers.youtube_id("https://example.com/watch?v=dQw4w9WgXcQ") is None
    assert ui_helpers.youtube_id("https://www.youtube.com/watch?v=short") is None
    assert ui_helpers.youtube_id("not a url") is None
    assert ui_helpers.youtube_id("") is None
    assert ui_helpers.youtube_id(None) is None


def test_youtube_thumbnail_builds_url_or_none():
    assert (
        ui_helpers.youtube_thumbnail("https://youtu.be/dQw4w9WgXcQ")
        == "https://img.youtube.com/vi/dQw4w9WgXcQ/mqdefault.jpg"
    )
    assert ui_helpers.youtube_thumbnail("https://example.com/x") is None


def test_domain_strips_www_and_path():
    assert ui_helpers.domain("https://blog.langchain.dev/post?x=1") == "blog.langchain.dev"
    assert ui_helpers.domain("https://www.example.com/a/b") == "example.com"
    assert ui_helpers.domain("") == ""
    assert ui_helpers.domain(None) == ""


def test_friendly_error_surfaces_runtime_message():
    exc = RuntimeError("Missing API key for LLM provider 'openai': set OPENAI_API_KEY")
    msg = ui_helpers.friendly_error(exc)
    assert "OPENAI_API_KEY" in msg
    assert "Traceback" not in msg


def test_friendly_error_wraps_unexpected():
    assert ui_helpers.friendly_error(TypeError("boom")).startswith("Something went wrong")
