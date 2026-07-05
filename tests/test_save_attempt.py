"""Tests for the save_attempt node.

All filesystem access is pointed at a tmp_path so tests never touch the repo's
real attempts/ directory. Covers the written JSON's shape (text-rendered wrong
answers, pretty-printed UTF-8) and that sequential saves get incrementing
attempt numbers both from state and from the directory fallback.
"""

import json
from datetime import datetime
from pathlib import Path

from src.nodes.save_attempt import save_attempt_node


def _question(topic_id: str, correct_index: int) -> dict:
    return {
        "topic_id": topic_id,
        "difficulty": "recall",
        "question": f"What about {topic_id}?",
        "options": ["opt-a", "opt-b", "opt-c", "opt-d"],
        "correct_index": correct_index,
        "explanation": "because.",
    }


def _state(attempt_number: int = 1) -> dict:
    return {
        "attempt_number": attempt_number,
        "score": 0.5,
        "passed": False,
        "per_topic_accuracy": {"overview": 0.5, "graph_api": 0.5},
        "gap_topics": ["graph_api"],
        "gap_summary": "Confuses edges with reducers.",
        # q0 answered correctly (index 0), q1 answered wrong (chose 2, correct 1).
        "questions": [_question("overview", 0), _question("graph_api", 1)],
        "user_answers": [0, 2],
        "recommendations": [
            {
                "kind": "video",
                "title": "Graph API deep dive",
                "url": "https://example.com/v",
                "gap_topic_id": "graph_api",
                "why": "targets the gap",
            }
        ],
    }


def test_writes_expected_json(tmp_path):
    now = datetime(2026, 7, 5, 12, 30, 0)
    result = save_attempt_node(
        _state(attempt_number=1), attempts_dir=str(tmp_path), now=now
    )

    assert result == {}  # node writes state nothing

    path = tmp_path / "attempt_1.json"
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["attempt_number"] == 1
    assert data["timestamp"] == "2026-07-05T12:30:00"
    assert data["score"] == 0.5
    assert data["passed"] is False
    assert data["per_topic_accuracy"] == {"overview": 0.5, "graph_api": 0.5}
    assert data["gap_topics"] == ["graph_api"]
    assert data["gap_summary"] == "Confuses edges with reducers."
    assert data["recommendations"][0]["url"] == "https://example.com/v"

    # Only the missed question (q1) is recorded, as text — not option indices.
    assert data["wrong_questions"] == [
        {
            "topic_id": "graph_api",
            "question": "What about graph_api?",
            "your_answer": "opt-c",
            "correct_answer": "opt-b",
        }
    ]


def test_missing_answer_records_null_your_answer(tmp_path):
    state = _state(attempt_number=1)
    state["user_answers"] = [0]  # q1 unanswered -> counts as wrong, null text

    save_attempt_node(state, attempts_dir=str(tmp_path), now=datetime(2026, 1, 1))
    data = json.loads((tmp_path / "attempt_1.json").read_text(encoding="utf-8"))

    assert len(data["wrong_questions"]) == 1
    assert data["wrong_questions"][0]["your_answer"] is None
    assert data["wrong_questions"][0]["correct_answer"] == "opt-b"


def test_json_is_pretty_printed(tmp_path):
    save_attempt_node(_state(1), attempts_dir=str(tmp_path), now=datetime(2026, 1, 1))
    text = (tmp_path / "attempt_1.json").read_text(encoding="utf-8")
    # Indented (pretty) JSON spans multiple lines with 2-space indentation.
    assert "\n" in text
    assert '\n  "attempt_number": 1' in text


def test_attempt_number_from_state(tmp_path):
    save_attempt_node(_state(3), attempts_dir=str(tmp_path), now=datetime(2026, 1, 1))
    assert (tmp_path / "attempt_3.json").is_file()


def test_sequential_saves_increment_via_directory_fallback(tmp_path):
    # With no attempt_number in state, the node derives N from the directory.
    first = _state(1)
    del first["attempt_number"]
    second = _state(1)
    del second["attempt_number"]

    save_attempt_node(first, attempts_dir=str(tmp_path), now=datetime(2026, 1, 1))
    save_attempt_node(second, attempts_dir=str(tmp_path), now=datetime(2026, 1, 1))

    assert (tmp_path / "attempt_1.json").is_file()
    assert (tmp_path / "attempt_2.json").is_file()
    data2 = json.loads((tmp_path / "attempt_2.json").read_text(encoding="utf-8"))
    assert data2["attempt_number"] == 2


def test_creates_missing_attempts_dir(tmp_path):
    nested = tmp_path / "does" / "not" / "exist"
    save_attempt_node(_state(1), attempts_dir=str(nested), now=datetime(2026, 1, 1))
    assert (nested / "attempt_1.json").is_file()
