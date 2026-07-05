"""LangGraph state schema for the quiz agent.

`QuizState` is the single TypedDict threaded through every node in the
StateGraph. The `recommendations` and `search_errors` keys use an `operator.add`
reducer so the two parallel search nodes (search_youtube || search_articles) can
each return a list and have LangGraph merge them cleanly.
"""

from typing import TypedDict, Annotated
import operator


class QuizState(TypedDict):
    enabled_topics: list[dict]
    attempt_number: int
    previous_gaps: list[str]
    questions: list[dict]
    user_answers: list[int]
    score: float
    per_topic_accuracy: dict[str, float]
    gap_topics: list[str]
    gap_summary: str
    recommendations: Annotated[list[dict], operator.add]
    search_errors: Annotated[list[dict], operator.add]
    passed: bool
