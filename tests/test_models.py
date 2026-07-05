"""Validation tests for the Pydantic models in src/models.py.

These lock the project rules into the schema: exactly 4 options per question,
a correct_index in [0, 3], and exactly 20 questions per quiz.
"""

import pytest
from pydantic import ValidationError

from src.models import MCQQuestion, QuizSet


def _valid_question(**overrides) -> dict:
    base = dict(
        topic_id="overview",
        difficulty="recall",
        question="What is LangGraph?",
        options=["A", "B", "C", "D"],
        correct_index=0,
        explanation="It builds stateful agent graphs.",
    )
    base.update(overrides)
    return base


def test_mcq_accepts_exactly_four_options():
    q = MCQQuestion(**_valid_question())
    assert len(q.options) == 4


def test_mcq_rejects_three_options():
    with pytest.raises(ValidationError):
        MCQQuestion(**_valid_question(options=["A", "B", "C"]))


def test_mcq_rejects_five_options():
    with pytest.raises(ValidationError):
        MCQQuestion(**_valid_question(options=["A", "B", "C", "D", "E"]))


def test_mcq_rejects_correct_index_four():
    with pytest.raises(ValidationError):
        MCQQuestion(**_valid_question(correct_index=4))


def test_quizset_accepts_twenty_questions():
    quiz = QuizSet(questions=[_valid_question() for _ in range(20)])
    assert len(quiz.questions) == 20


def test_quizset_rejects_nineteen_questions():
    with pytest.raises(ValidationError):
        QuizSet(questions=[_valid_question() for _ in range(19)])
