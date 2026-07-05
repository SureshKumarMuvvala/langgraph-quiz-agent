"""Tests for the analyze_gaps node.

The LLM seam (`src.llm.generate_text`) is monkeypatched so no network call
happens. Covers gap-topic selection/ranking (below threshold, worst-first with a
missed-count tie-break) and that the summary is taken verbatim from the LLM.
"""

from src import llm
from src.nodes.analyze_gaps import analyze_gaps_node

QUIZ_CONFIG = {"gap_topic_threshold": 0.60}
# The fallback path also needs the pass threshold to know which topics are
# "relative weak spots" (below the pass bar but not below the gap bar).
QUIZ_CONFIG_FULL = {"gap_topic_threshold": 0.60, "pass_threshold": 0.70}


def _questions(topic_counts: dict[str, int]) -> list[dict]:
    """Build `count` four-option questions (correct_index=0) per topic_id."""
    questions: list[dict] = []
    for tid, count in topic_counts.items():
        for _ in range(count):
            questions.append(
                {
                    "topic_id": tid,
                    "difficulty": "recall",
                    "question": "?",
                    "options": ["w", "x", "y", "z"],
                    "correct_index": 0,
                    "explanation": "e",
                }
            )
    return questions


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


# --- failed-attempt fallback (bug fix) -----------------------------------


def test_failed_at_threshold_falls_back_to_two_weakest(monkeypatch):
    """A failed attempt with NO below-threshold topic still gets gap_topics.

    Both topics sit exactly at the 0.60 gap threshold (not below it), so the
    strict rule yields nothing — yet the attempt FAILED (overall < pass), so the
    fallback must surface the two weakest topics rather than an empty list.
    """
    _fake_llm(monkeypatch)
    # a and b both 6/10 correct -> 0.60 accuracy, 4 missed each.
    questions = _questions({"a": 10, "b": 10})
    user_answers = ([0] * 6 + [1] * 4) + ([0] * 6 + [1] * 4)
    state = {
        "passed": False,
        "per_topic_accuracy": {"a": 0.60, "b": 0.60},
        "questions": questions,
        "user_answers": user_answers,
        "enabled_topics": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG_FULL)

    # Non-empty: the two weakest topics (tie broken by topic order a, then b).
    assert result["gap_topics"] == ["a", "b"]
    assert result["gap_summary"] != ""


def test_failed_with_one_topic_enabled_falls_back_to_that_topic(monkeypatch):
    """min(2, n_enabled) caps the fallback at the single enabled topic."""
    _fake_llm(monkeypatch)
    questions = _questions({"a": 20})
    user_answers = [0] * 12 + [1] * 8  # 12/20 -> 0.60, below pass 0.70
    state = {
        "passed": False,
        "per_topic_accuracy": {"a": 0.60},
        "questions": questions,
        "user_answers": user_answers,
        "enabled_topics": [{"id": "a", "name": "A"}],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG_FULL)

    assert result["gap_topics"] == ["a"]


def test_failed_single_genuine_gap_not_padded_with_aced_topic(monkeypatch):
    """A real below-threshold gap stays alone; an aced topic is never added.

    Topic b is a genuine gap; topic a was aced (1.0, at/above the pass bar) so it
    is NOT a relative weak spot and must not be padded in.
    """
    _fake_llm(monkeypatch)
    questions = _questions({"a": 10, "b": 10})
    user_answers = ([0] * 10) + ([0] * 1 + [1] * 9)  # a: 1.0, b: 0.1
    state = {
        "passed": False,
        "per_topic_accuracy": {"a": 1.0, "b": 0.1},
        "questions": questions,
        "user_answers": user_answers,
        "enabled_topics": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG_FULL)

    assert result["gap_topics"] == ["b"]


def test_passed_attempt_never_triggers_fallback(monkeypatch):
    """passed=True keeps the strict behavior: no gaps, no LLM call."""
    calls = _fake_llm(monkeypatch)
    state = {
        "passed": True,
        "per_topic_accuracy": {"a": 0.60, "b": 0.60},
        "questions": _questions({"a": 10, "b": 10}),
        "user_answers": ([0] * 6 + [1] * 4) * 2,
        "enabled_topics": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
    }

    result = analyze_gaps_node(state, quiz_config=QUIZ_CONFIG_FULL)

    assert result["gap_topics"] == []
    assert result["gap_summary"] == ""
    assert calls["count"] == 0
