"""Tests for the generate_quiz node and its allocation planner.

The single network seam (`src.llm.generate_structured`) is monkeypatched with a
canned-response fake, so these tests never hit the Anthropic API and never need
a key. The pure planning half (`build_plan`) is exercised directly.
"""

import pytest

from src.models import MCQQuestion, QuizSet
from src.nodes.generate_quiz import build_plan, generate_quiz_node

# --- fixtures / builders --------------------------------------------------

ENABLED = [
    {"id": "overview", "name": "Overview"},
    {"id": "graph_api", "name": "Graph API"},
]

QUIZ_CONFIG = {"num_questions": 20, "retake_gap_bias": 0.40}


def _question(topic_id: str, correct_index: int = 0) -> MCQQuestion:
    return MCQQuestion(
        topic_id=topic_id,
        difficulty="recall",
        question="What is it?",
        options=["A", "B", "C", "D"],
        correct_index=correct_index,
        explanation="Because the docs say so.",
    )


def _quizset(topic_counts: dict[str, int]) -> QuizSet:
    """Build a QuizSet with the given per-topic question counts (must sum to 20)."""
    questions: list[MCQQuestion] = []
    for topic_id, n in topic_counts.items():
        questions.extend(_question(topic_id) for _ in range(n))
    return QuizSet(questions=questions)


def _counts(topics: list[dict]) -> dict[str, int]:
    return {t["topic_id"]: t["count"] for t in topics}


class _Fake:
    """A stand-in for generate_structured that replays a queue of responses."""

    def __init__(self, *responses: QuizSet) -> None:
        self._responses = list(responses)
        self.calls = 0

    def __call__(self, prompt: str, schema) -> QuizSet:
        self.calls += 1
        # Repeat the last response if called more times than responses queued.
        idx = min(self.calls - 1, len(self._responses) - 1)
        return self._responses[idx]


# --- allocation math ------------------------------------------------------

def test_allocation_two_topics_splits_evenly():
    plan = build_plan(ENABLED, [], num_questions=20, retake_gap_bias=0.40)
    assert _counts(plan["topics"]) == {"overview": 10, "graph_api": 10}


def test_allocation_three_topics_rounds_seven_seven_six():
    enabled = ENABLED + [{"id": "tools", "name": "Tools"}]
    plan = build_plan(enabled, [], num_questions=20, retake_gap_bias=0.40)
    assert _counts(plan["topics"]) == {"overview": 7, "graph_api": 7, "tools": 6}


def test_difficulty_mix_sums_and_matches_targets():
    plan = build_plan(ENABLED, [], num_questions=20, retake_gap_bias=0.40)
    diff = plan["difficulty"]
    assert diff == {"recall": 6, "conceptual": 10, "code_reading": 4}
    assert sum(diff.values()) == 20


# --- retake bias ----------------------------------------------------------

def test_retake_bias_steers_questions_to_gap_topic():
    plan = build_plan(
        ENABLED, ["graph_api"], num_questions=20, retake_gap_bias=0.40
    )
    counts = _counts(plan["topics"])
    assert counts["graph_api"] == 8  # round(20 * 0.4)
    assert counts["overview"] == 12
    assert sum(counts.values()) == 20


def test_retake_ignores_gap_that_is_no_longer_enabled():
    # A prior gap that isn't enabled anymore falls back to an even spread.
    plan = build_plan(
        ENABLED, ["persistence"], num_questions=20, retake_gap_bias=0.40
    )
    assert _counts(plan["topics"]) == {"overview": 10, "graph_api": 10}


# --- validation / retry ---------------------------------------------------

def test_disabled_topic_triggers_one_retry_then_raises(monkeypatch):
    bad = _quizset({"overview": 10, "not_a_topic": 10})
    fake = _Fake(bad, bad)  # both attempts invalid
    monkeypatch.setattr("src.llm.generate_structured", fake)

    with pytest.raises(RuntimeError, match="after a retry"):
        generate_quiz_node(
            {"enabled_topics": ENABLED, "previous_gaps": []},
            quiz_config=QUIZ_CONFIG,
        )
    assert fake.calls == 2  # original + exactly one retry


def test_retry_recovers_when_second_response_is_valid(monkeypatch):
    bad = _quizset({"overview": 10, "not_a_topic": 10})
    good = _quizset({"overview": 10, "graph_api": 10})
    fake = _Fake(bad, good)
    monkeypatch.setattr("src.llm.generate_structured", fake)

    result = generate_quiz_node(
        {"enabled_topics": ENABLED, "previous_gaps": []},
        quiz_config=QUIZ_CONFIG,
    )
    assert fake.calls == 2
    assert len(result["questions"]) == 20


# --- happy path -----------------------------------------------------------

def test_happy_path_returns_twenty_serialized_questions(monkeypatch):
    fake = _Fake(_quizset({"overview": 10, "graph_api": 10}))
    monkeypatch.setattr("src.llm.generate_structured", fake)

    result = generate_quiz_node(
        {"enabled_topics": ENABLED, "previous_gaps": []},
        quiz_config=QUIZ_CONFIG,
    )

    assert fake.calls == 1
    questions = result["questions"]
    assert len(questions) == 20
    # Serialized to plain dicts (model_dump), not Pydantic models.
    assert all(isinstance(q, dict) for q in questions)
    assert all(q["topic_id"] in {"overview", "graph_api"} for q in questions)
    assert all(set(q) >= {"topic_id", "options", "correct_index"} for q in questions)
