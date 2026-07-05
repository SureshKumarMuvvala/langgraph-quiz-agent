"""Tests for the grade node's scoring.

A crafted 20-question set with known correct answers is scored against scripted
user answers to pin down the overall score, per-topic accuracies, and the exact
point at which pass/fail flips (14/20 passes, 13/20 fails at a 0.70 threshold).
Printing is left to run; only the returned values are asserted.
"""

from src.nodes.grade import grade_node

QUIZ_CONFIG = {"pass_threshold": 0.70, "gap_topic_threshold": 0.60}

ENABLED = [
    {"id": "overview", "name": "Overview"},
    {"id": "graph_api", "name": "Graph API"},
]


def _question(topic_id: str) -> dict:
    # Correct answer is always index 0; a wrong answer is any other index.
    return {
        "topic_id": topic_id,
        "difficulty": "recall",
        "question": "What is it?",
        "options": ["right", "wrong1", "wrong2", "wrong3"],
        "correct_index": 0,
        "explanation": "Index 0 is correct.",
    }


def _quiz(overview_n: int, graph_n: int) -> list[dict]:
    return (
        [_question("overview") for _ in range(overview_n)]
        + [_question("graph_api") for _ in range(graph_n)]
    )


def _answers(overview_correct: int, overview_n: int, graph_correct: int, graph_n: int):
    """Answers: `*_correct` zeros (correct) then the rest ones (wrong), per topic."""
    overview = [0] * overview_correct + [1] * (overview_n - overview_correct)
    graph = [0] * graph_correct + [1] * (graph_n - graph_correct)
    return overview + graph


def test_known_55_percent_and_per_topic_accuracies():
    # overview: 6/10 correct, graph_api: 5/10 correct -> 11/20 = 55%.
    questions = _quiz(10, 10)
    user_answers = _answers(6, 10, 5, 10)

    result = grade_node(
        {"questions": questions, "user_answers": user_answers, "enabled_topics": ENABLED},
        quiz_config=QUIZ_CONFIG,
    )

    assert result["score"] == 0.55
    assert result["per_topic_accuracy"] == {"overview": 0.6, "graph_api": 0.5}
    assert result["passed"] is False


def test_passed_true_at_exactly_fourteen_of_twenty():
    questions = _quiz(20, 0)
    user_answers = _answers(14, 20, 0, 0)  # 14/20 = 0.70

    result = grade_node(
        {"questions": questions, "user_answers": user_answers, "enabled_topics": ENABLED},
        quiz_config=QUIZ_CONFIG,
    )

    assert result["score"] == 0.70
    assert result["passed"] is True


def test_passed_false_at_thirteen_of_twenty():
    questions = _quiz(20, 0)
    user_answers = _answers(13, 20, 0, 0)  # 13/20 = 0.65

    result = grade_node(
        {"questions": questions, "user_answers": user_answers, "enabled_topics": ENABLED},
        quiz_config=QUIZ_CONFIG,
    )

    assert result["score"] == 0.65
    assert result["passed"] is False
