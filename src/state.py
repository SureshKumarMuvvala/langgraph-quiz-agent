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
    # Timer fields (all default-absent when quiz.timer is disabled). load_config
    # seeds timer_enabled / time_limit_minutes / timer_grace_seconds from
    # topics.yaml; administer_test (CLI) and QuizService (web) fill
    # duration_seconds / timed_out when they finish the run.
    timer_enabled: bool
    time_limit_minutes: int
    timer_grace_seconds: int
    duration_seconds: int
    timed_out: bool
