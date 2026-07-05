"""Pydantic models for structured LLM output.

These models are the schemas Claude fills via `.with_structured_output()` so we
never parse free text. `MCQQuestion`/`QuizSet` shape the generated quiz;
`Recommendation` shapes each ranked video/article. Field constraints enforce the
project rules (exactly 4 options, one correct answer in range, 20 questions).
"""

from pydantic import BaseModel, Field
from typing import Literal


class MCQQuestion(BaseModel):
    """A single multiple-choice question tagged with its source topic."""

    topic_id: str
    difficulty: Literal["recall", "conceptual", "code_reading"]
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str


class QuizSet(BaseModel):
    """A full quiz: exactly 20 MCQs."""

    questions: list[MCQQuestion] = Field(min_length=20, max_length=20)


class Recommendation(BaseModel):
    """A single learning resource targeting a specific knowledge gap."""

    kind: Literal["video", "article"]
    title: str
    url: str
    gap_topic_id: str
    why: str


class SearchQuery(BaseModel):
    """One search-engine query, tied to the gap topic it is meant to address."""

    gap_topic_id: str
    query: str


class SearchQueries(BaseModel):
    """The set of queries Claude writes for a search node (1-2 per gap topic)."""

    queries: list[SearchQuery] = Field(min_length=1)


class RankedPick(BaseModel):
    """Claude's pick of one candidate result, mapped to a gap with a reason.

    `url` must match one of the candidate URLs offered to the model; the node
    uses it to look the chosen resource's title back up.
    """

    url: str
    gap_topic_id: str
    why: str


class RankedPicks(BaseModel):
    """The ranked shortlist Claude returns when choosing the best resources."""

    picks: list[RankedPick]
