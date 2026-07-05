"""analyze_gaps node — pinpoints weak topics and describes the misunderstanding.

Reads state: per_topic_accuracy, questions, user_answers, enabled_topics.
Writes state: gap_topics, gap_summary.

Runs only on the failing branch (score < pass_threshold). It ranks the
below-threshold topics worst-first and asks Claude for a short plain-English
description of what the learner actually got wrong — that summary later drives
the YouTube/article search queries.

The gap-topic threshold comes from the `quiz` block of topics.yaml, injected as
`quiz_config` (tests pass it directly; the real graph lets it default to loading
topics.yaml). The LLM call goes through `src.llm.generate_text`, the mockable
seam, so tests never hit the network.
"""

from __future__ import annotations

from src import llm
from src.config import load_config
from src.state import QuizState


def _missed_counts(questions: list[dict], user_answers: list[int]) -> dict[str, int]:
    """Count wrong answers per topic_id (a missing answer counts as wrong)."""
    missed: dict[str, int] = {}
    for i, question in enumerate(questions):
        answer = user_answers[i] if i < len(user_answers) else None
        if answer != question["correct_index"]:
            tid = question["topic_id"]
            missed[tid] = missed.get(tid, 0) + 1
    return missed


def _rank_gaps(
    per_topic_accuracy: dict[str, float],
    threshold: float,
    missed: dict[str, int],
) -> list[str]:
    """Return below-threshold topic_ids, worst accuracy first.

    Tie-break: among topics with equal accuracy, the one with more missed
    questions ranks first.
    """
    gaps = [tid for tid, acc in per_topic_accuracy.items() if acc < threshold]
    return sorted(gaps, key=lambda tid: (per_topic_accuracy[tid], -missed.get(tid, 0)))


def _wrong_questions(
    questions: list[dict],
    user_answers: list[int],
    gap_topics: set[str],
) -> list[dict]:
    """Wrong questions belonging to a gap topic (for the summary prompt)."""
    wrong: list[dict] = []
    for i, question in enumerate(questions):
        if question["topic_id"] not in gap_topics:
            continue
        answer = user_answers[i] if i < len(user_answers) else None
        if answer != question["correct_index"]:
            wrong.append(question)
    return wrong


def _summary_prompt(
    wrong: list[dict],
    gap_topics: list[str],
    names: dict[str, str],
) -> str:
    """Build the prompt asking Claude to describe the learner's misunderstanding."""
    gap_lines = [f"- {names.get(tid, tid)} ({tid})" for tid in gap_topics]

    if wrong:
        q_blocks = []
        for q in wrong:
            correct = q["options"][q["correct_index"]]
            q_blocks.append(
                f"[topic: {q['topic_id']}] {q['question']}\n"
                f"  correct answer: {correct}"
            )
        questions_section = "\n\n".join(q_blocks)
    else:
        questions_section = "(no individual questions recorded)"

    return (
        "A learner just took a LangGraph (Python) quiz and scored below the pass "
        "threshold. Their weakest topics were:\n"
        f"{chr(10).join(gap_lines)}\n\n"
        "Here are the questions they got wrong, with the correct answers:\n\n"
        f"{questions_section}\n\n"
        "In 3-5 sentences of plain English, describe specifically what this "
        "learner appears to misunderstand about these topics. Be concrete about "
        "the concepts they are confusing, so the description can drive targeted "
        "searches for videos and articles. Do not list resources; just diagnose "
        "the gaps."
    )


def analyze_gaps_node(state: QuizState, *, quiz_config: dict | None = None) -> dict:
    """Identify gap topics and summarize the learner's misunderstanding.

    Reads state: per_topic_accuracy, questions, user_answers, enabled_topics.
    Writes state: gap_topics (worst-first topic_ids), gap_summary (prose).

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies
    gap_topic_threshold; it defaults to loading topics.yaml.
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]
    threshold = quiz_config["gap_topic_threshold"]

    per_topic_accuracy = state.get("per_topic_accuracy") or {}
    questions = state.get("questions") or []
    user_answers = state.get("user_answers") or []
    names = {t["id"]: t["name"] for t in state.get("enabled_topics") or []}

    missed = _missed_counts(questions, user_answers)
    gap_topics = _rank_gaps(per_topic_accuracy, threshold, missed)

    if not gap_topics:
        return {"gap_topics": [], "gap_summary": ""}

    wrong = _wrong_questions(questions, user_answers, set(gap_topics))
    gap_summary = llm.generate_text(_summary_prompt(wrong, gap_topics, names))

    return {"gap_topics": gap_topics, "gap_summary": gap_summary}
