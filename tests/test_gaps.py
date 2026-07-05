"""Tests for the analyze_gaps node.

The LLM seam (`src.llm.generate_text`) is monkeypatched so no network call
happens. Covers gap-topic selection/ranking (below threshold, worst-first with a
missed-count tie-break) and that the summary is taken verbatim from the LLM.
"""

from src import llm
from src.nodes.analyze_gaps import analyze_gaps_node

QUIZ_CONFIG = {"gap_topic_threshold": 0.60}


def _fake_llm(monkeypatch, reply="You confuse reducers with plain assignment."):
    """Monkeypatch generate_text to record its prompt and return a canned reply."""
    calls = {"count": 0, "prompt": None}

    def fake(prompt: str) -> str:
        calls["count"] += 1
        calls["prompt"] = prompt
        return reply

    monkeypatch.setattr(llm, "generate_text", fake)
    return calls


def test_gap_topics_selected_and_ranked_worst_first(monkeypatch):
    _fake_llm(monkeypatch)
    state = {
        "per_topic_accuracy": {"a": 0.5, "b": 0.9, "c": 0.3},
        "questions": [],
        "user_answers": [],
        "enabled_topics": [],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG)

    # b (0.9) is above threshold; c (0.3) is worse than a (0.5).
    assert result["gap_topics"] == ["c", "a"]


def test_gap_summary_taken_verbatim_from_llm(monkeypatch):
    calls = _fake_llm(monkeypatch, reply="A precise diagnosis.")
    state = {
        "per_topic_accuracy": {"a": 0.5, "c": 0.3},
        "questions": [],
        "user_answers": [],
        "enabled_topics": [],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG)

    assert result["gap_summary"] == "A precise diagnosis."
    assert calls["count"] == 1


def test_missed_count_breaks_accuracy_ties(monkeypatch):
    _fake_llm(monkeypatch)
    # a and c both 0.5, but c has more missed questions -> c ranks first.
    def q(topic_id, correct_index):
        return {
            "topic_id": topic_id,
            "difficulty": "recall",
            "question": "?",
            "options": ["w", "x", "y", "z"],
            "correct_index": correct_index,
            "explanation": "e",
        }

    # topic a: 2 questions, 1 wrong (0.5). topic c: 4 questions, 2 wrong (0.5).
    questions = [
        q("a", 0), q("a", 0),
        q("c", 0), q("c", 0), q("c", 0), q("c", 0),
    ]
    user_answers = [0, 1, 0, 0, 1, 1]  # a: 1 wrong; c: 2 wrong

    state = {
        "per_topic_accuracy": {"a": 0.5, "c": 0.5},
        "questions": questions,
        "user_answers": user_answers,
        "enabled_topics": [],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG)

    assert result["gap_topics"] == ["c", "a"]


def test_no_gaps_returns_empty_and_skips_llm(monkeypatch):
    calls = _fake_llm(monkeypatch)
    state = {
        "per_topic_accuracy": {"a": 0.8, "b": 0.9},
        "questions": [],
        "user_answers": [],
        "enabled_topics": [],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG)

    assert result["gap_topics"] == []
    assert result["gap_summary"] == ""
    assert calls["count"] == 0
