"""generate_quiz node — builds a fresh 20-question quiz via Claude.

Reads state: enabled_topics, previous_gaps.
Writes state: questions (list of serialized MCQQuestion dicts).

The node is deliberately split into a deterministic planning half and a single
LLM call:

1. `build_plan` decides — in pure Python, before any network call — how many
   questions each enabled topic gets and the overall difficulty mix. On a retake
   (previous_gaps non-empty) a configurable share of questions is steered toward
   the still-enabled gap topics.
2. The plan is rendered into one prompt; Claude returns a `QuizSet` via
   structured output. The response is validated against the plan (count, enabled
   topics, per-topic counts within ±1, correct_index in range). A single retry
   with the validation errors appended is attempted before giving up.

All LLM access goes through `src.llm.generate_structured` (the one mockable
seam), so tests never hit the network.
"""

from __future__ import annotations

import random

from src import llm
from src.config import load_config
from src.models import QuizSet
from src.state import QuizState

# Whole-set difficulty mix: ~30% recall, ~50% conceptual, ~20% code_reading.
_RECALL_FRACTION = 0.30
_CODE_READING_FRACTION = 0.20

# Per-topic slack allowed between the plan and the model's actual output. The LLM
# is asked to hit the plan exactly but is given a little room so a valid quiz is
# not rejected over an off-by-one.
_TOPIC_COUNT_SLACK = 1


def _spread(count: int, keys: list[str]) -> dict[str, int]:
    """Distribute `count` items across `keys` as evenly as possible.

    The first `count % len(keys)` keys each receive one extra item, so the totals
    differ by at most one and always sum to `count`. Returns an empty dict when
    `keys` is empty.
    """
    if not keys:
        return {}
    base, remainder = divmod(count, len(keys))
    return {key: base + (1 if i < remainder else 0) for i, key in enumerate(keys)}


def _difficulty_counts(total: int) -> dict[str, int]:
    """Split `total` questions into the recall/conceptual/code_reading mix.

    recall and code_reading are rounded to their target fractions; conceptual
    absorbs the remainder so the three counts always sum to `total`.
    """
    recall = round(total * _RECALL_FRACTION)
    code_reading = round(total * _CODE_READING_FRACTION)
    conceptual = total - recall - code_reading
    return {
        "recall": recall,
        "conceptual": conceptual,
        "code_reading": code_reading,
    }


def build_plan(
    enabled_topics: list[dict],
    previous_gaps: list[str],
    num_questions: int,
    retake_gap_bias: float,
) -> dict:
    """Compute the per-topic question allocation and difficulty mix.

    Fresh run (no previous_gaps): all `num_questions` are spread as evenly as
    possible across the enabled topics.

    Retake (previous_gaps present): `round(num_questions * retake_gap_bias)`
    questions are spread across the still-enabled gap topics, and the remaining
    questions are spread across the other enabled topics (or, if every enabled
    topic is a gap, back across the gaps themselves).

    Returns a plan dict: {"total", "difficulty", "topics": [{topic_id, name,
    count}, ...]} with topics ordered as in `enabled_topics`.
    """
    names = {t["id"]: t["name"] for t in enabled_topics}
    enabled_ids = [t["id"] for t in enabled_topics]
    enabled_set = set(enabled_ids)

    # Preserve order, drop gaps that are no longer enabled, and de-duplicate.
    gap_ids: list[str] = []
    for gap in previous_gaps:
        if gap in enabled_set and gap not in gap_ids:
            gap_ids.append(gap)

    counts: dict[str, int] = {tid: 0 for tid in enabled_ids}

    if gap_ids:
        gap_total = min(round(num_questions * retake_gap_bias), num_questions)
        for tid, extra in _spread(gap_total, gap_ids).items():
            counts[tid] += extra

        remaining = num_questions - gap_total
        non_gap = [tid for tid in enabled_ids if tid not in gap_ids]
        spread_targets = non_gap if non_gap else gap_ids
        for tid, extra in _spread(remaining, spread_targets).items():
            counts[tid] += extra
    else:
        for tid, extra in _spread(num_questions, enabled_ids).items():
            counts[tid] += extra

    topics = [
        {"topic_id": tid, "name": names[tid], "count": counts[tid]}
        for tid in enabled_ids
    ]
    return {
        "total": num_questions,
        "difficulty": _difficulty_counts(num_questions),
        "topics": topics,
    }


def _render_prompt(plan: dict, errors: str | None = None) -> str:
    """Render the allocation plan into the quiz-generation prompt.

    When `errors` is provided (the retry path) the prior validation failures are
    appended so the model can correct its next attempt.
    """
    lines = [
        f"{t['topic_id']}  |  {t['name']}  |  {t['count']} question(s)"
        for t in plan["topics"]
    ]
    diff = plan["difficulty"]
    prompt = f"""You are generating a multiple-choice quiz on LangGraph (Python).

Produce EXACTLY {plan['total']} questions following this per-topic allocation
(topic_id | topic name | how many questions):

{chr(10).join(lines)}

Overall difficulty mix across the whole {plan['total']}-question set:
- recall: {diff['recall']}
- conceptual: {diff['conceptual']}
- code_reading: {diff['code_reading']}

Strict rules:
- Content MUST stay within the LangGraph Python documentation at
  https://docs.langchain.com/oss/python/langgraph/* . Do NOT ask LangChain-only
  or LangSmith-only trivia.
- Tag every question with a topic_id taken EXACTLY from the allocation above and
  honor the per-topic counts.
- Every question has EXACTLY 4 options with EXACTLY one correct answer; set
  correct_index (0-3) to the correct option and provide plausible, non-obvious
  distractors for the other three.
- code_reading questions MUST include a short, realistic LangGraph code snippet
  inside the question text and ask the reader to reason about it.
- Give each question a one-line explanation of why the correct answer is right.
- Return the QuizSet schema and nothing else."""

    if errors:
        prompt += (
            "\n\nYour previous attempt was rejected for these reasons; fix ALL of"
            f" them:\n{errors}"
        )
    return prompt


def _validate(quiz: QuizSet, plan: dict) -> list[str]:
    """Check a generated quiz against the plan; return a list of error strings.

    An empty list means the quiz is acceptable. Validates: total count, that
    every topic_id is enabled, per-topic counts within ±slack of the plan, and
    correct_index in [0, 3].
    """
    errors: list[str] = []

    if len(quiz.questions) != plan["total"]:
        errors.append(
            f"Expected {plan['total']} questions, got {len(quiz.questions)}."
        )

    planned = {t["topic_id"]: t["count"] for t in plan["topics"]}
    enabled_ids = set(planned)

    actual: dict[str, int] = {}
    for q in quiz.questions:
        actual[q.topic_id] = actual.get(q.topic_id, 0) + 1
        if q.topic_id not in enabled_ids:
            errors.append(
                f"topic_id '{q.topic_id}' is not one of the enabled topics: "
                f"{sorted(enabled_ids)}."
            )
        if not 0 <= q.correct_index <= 3:
            errors.append(
                f"correct_index {q.correct_index} out of range for a question "
                f"tagged '{q.topic_id}'."
            )

    for topic_id, want in planned.items():
        got = actual.get(topic_id, 0)
        if abs(got - want) > _TOPIC_COUNT_SLACK:
            errors.append(
                f"Topic '{topic_id}' expected ~{want} question(s) "
                f"(±{_TOPIC_COUNT_SLACK}), got {got}."
            )

    return errors


def generate_quiz_node(state: QuizState, *, quiz_config: dict | None = None) -> dict:
    """Generate the quiz for this attempt.

    Reads state: enabled_topics, previous_gaps.
    Writes state: questions (list of serialized MCQQuestion dicts).

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies
    num_questions and retake_gap_bias; it defaults to loading topics.yaml so the
    real graph can call the node with just `state`, while tests inject a config.

    Raises:
        RuntimeError: if the model still returns an invalid quiz after one retry.
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]

    plan = build_plan(
        enabled_topics=state["enabled_topics"],
        previous_gaps=state.get("previous_gaps") or [],
        num_questions=quiz_config["num_questions"],
        retake_gap_bias=quiz_config["retake_gap_bias"],
    )

    errors: str | None = None
    for attempt in range(2):
        quiz = llm.generate_structured(_render_prompt(plan, errors), QuizSet)
        problems = _validate(quiz, plan)
        if not problems:
            questions = [q.model_dump() for q in quiz.questions]
            random.shuffle(questions)
            return {"questions": questions}
        errors = "\n".join(f"- {p}" for p in problems)

    raise RuntimeError(
        "generate_quiz: LLM returned an invalid quiz after a retry:\n" + errors
    )
