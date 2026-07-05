"""Tests for the administer_test node's interactive loop.

Input is scripted by monkeypatching the module-level `input_fn`, so the loop
runs without a TTY. Covers letter-to-index mapping, case-insensitivity, an
invalid entry that triggers a re-prompt, and the confirmed-quit path.
"""

import pytest

from src.nodes import administer_test
from src.nodes.administer_test import administer_test_node

ENABLED = [
    {"id": "overview", "name": "Overview"},
    {"id": "graph_api", "name": "Graph API"},
]


def _question(topic_id: str, correct_index: int = 0) -> dict:
    return {
        "topic_id": topic_id,
        "difficulty": "recall",
        "question": "What is it?",
        "options": ["opt A", "opt B", "opt C", "opt D"],
        "correct_index": correct_index,
        "explanation": "Because the docs say so.",
    }


def _scripted(monkeypatch, answers):
    """Feed `answers` to the node one input() call at a time."""
    it = iter(answers)
    monkeypatch.setattr(administer_test, "input_fn", lambda *a, **k: next(it))


def test_letters_map_to_indices(monkeypatch):
    questions = [_question("overview"), _question("graph_api"), _question("overview")]
    _scripted(monkeypatch, ["a", "b", "d"])

    result = administer_test_node({"questions": questions, "enabled_topics": ENABLED})

    assert result["user_answers"] == [0, 1, 3]


def test_case_insensitive_and_whitespace(monkeypatch):
    questions = [_question("overview"), _question("overview")]
    _scripted(monkeypatch, [" C ", "B"])

    result = administer_test_node({"questions": questions, "enabled_topics": ENABLED})

    assert result["user_answers"] == [2, 1]


def test_invalid_entry_is_reprompted(monkeypatch):
    questions = [_question("overview")]
    # 'z' is invalid and '' is invalid; the loop must keep asking until 'c'.
    _scripted(monkeypatch, ["z", "", "c"])

    result = administer_test_node({"questions": questions, "enabled_topics": ENABLED})

    assert result["user_answers"] == [2]


def test_answers_map_to_correct_indices(monkeypatch):
    # A full run where every scripted answer equals the question's correct index.
    questions = [
        _question("overview", correct_index=0),
        _question("graph_api", correct_index=3),
        _question("overview", correct_index=1),
    ]
    _scripted(monkeypatch, ["a", "d", "b"])

    result = administer_test_node({"questions": questions, "enabled_topics": ENABLED})

    assert result["user_answers"] == [q["correct_index"] for q in questions]


def test_quit_confirmed_raises_system_exit(monkeypatch):
    questions = [_question("overview"), _question("graph_api")]
    # First question: quit, then confirm 'y'.
    _scripted(monkeypatch, ["q", "y"])

    with pytest.raises(SystemExit):
        administer_test_node({"questions": questions, "enabled_topics": ENABLED})


def test_quit_declined_resumes(monkeypatch):
    questions = [_question("overview")]
    # Ask to quit, decline ('n'), then answer 'a'.
    _scripted(monkeypatch, ["q", "n", "a"])

    result = administer_test_node({"questions": questions, "enabled_topics": ENABLED})

    assert result["user_answers"] == [0]
