"""analyze_gaps node — pinpoints weak topics and describes the misunderstanding.

Reads state: per_topic_accuracy, questions, user_answers, enabled_topics.
Writes state: gap_topics, gap_summary.

Runs only on the failing branch (score < pass_threshold). It ranks the
below-threshold topics worst-first and asks Claude for a short plain-English
description of what the learner actually got wrong — that summary later drives
the YouTube/article search queries.

Because the attempt FAILED, `gap_topics` must never come back empty (an empty
list would leave the learner with a bare "Recommended videos" header and no
resources). The primary rule is unchanged: topics whose accuracy is below
`gap_topic_threshold`, worst-first. When that strict set has fewer than
min(2, enabled topics) entries, a fallback tops it up with the lowest-accuracy
"relative weak spots" — topics that still dragged the learner below the pass bar
(accuracy < pass_threshold) without falling under the gap threshold. Because a
failed overall score guarantees at least one topic sits below the pass bar, the
fallback pool is always non-empty on a failure. The gap_summary is framed to
say when these are relative weak spots rather than hard gaps, so the search
queries are worded appropriately.

The thresholds come from the `quiz` block of topics.yaml, injected as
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


def _relative_weak_spots(
    per_topic_accuracy: dict[str, float],
    pass_threshold: float,
    missed: dict[str, int],
    order: dict[str, int],
    already: set[str],
    needed: int,
) -> list[str]:
    """Lowest-accuracy topics to top a deficient gap list up to the target.

    Only topics BELOW the pass threshold (those that actually dragged the score
    down) and not already chosen count as relative weak spots — an aced topic is
    never recommended for study. Ranked worst accuracy first, tie-broken by more
    missed questions, then topic order. Returns at most `needed` ids.
    """
    if needed <= 0:
        return []
    candidates = [
        tid
        for tid, acc in per_topic_accuracy.items()
        if tid not in already and acc < pass_threshold
    ]
    candidates.sort(
        key=lambda tid: (
            per_topic_accuracy[tid],
            -missed.get(tid, 0),
            order.get(tid, len(order)),
        )
    )
    return candidates[:needed]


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
    *,
    relative: bool = False,
) -> str:
    """Build the prompt asking Claude to describe the learner's misunderstanding.

    `relative` is set when the topic list was topped up with relative weak spots
    (no topic fell below the hard gap threshold); the prompt then tells Claude to
    frame the diagnosis as "relative weak spots" so downstream search queries are
    worded appropriately rather than implying a severe knowledge gap.
    """
    gap_lines = [f"- {names.get(tid, tid)} ({tid})" for tid in gap_topics]

    framing = (
        "These are the learner's RELATIVE weakest topics: they failed the quiz "
        "overall, but no single topic fell below the hard gap threshold, so treat "
        "these as relative weak spots to reinforce rather than severe gaps.\n\n"
        if relative
        else ""
    )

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
        f"{framing}"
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

    Reads state: passed, per_topic_accuracy, questions, user_answers,
    enabled_topics.
    Writes state: gap_topics (worst-first topic_ids), gap_summary (prose).

    On a FAILED attempt (``passed`` is False) gap_topics is guaranteed non-empty:
    the strict below-`gap_topic_threshold` set is topped up to min(2, enabled
    topics) with the lowest-accuracy relative weak spots (topics still below
    `pass_threshold`). Passed attempts keep the strict behavior.

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies
    gap_topic_threshold and pass_threshold; it defaults to loading topics.yaml.
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]
    threshold = quiz_config["gap_topic_threshold"]

    per_topic_accuracy = state.get("per_topic_accuracy") or {}
    questions = state.get("questions") or []
    user_answers = state.get("user_answers") or []
    enabled = state.get("enabled_topics") or []
    names = {t["id"]: t["name"] for t in enabled}

    missed = _missed_counts(questions, user_answers)
    gap_topics = _rank_gaps(per_topic_accuracy, threshold, missed)

    # Fallback: a failed attempt must never leave the learner with no gaps. Top
    # the strict set up to min(2, enabled topics) with relative weak spots.
    used_fallback = False
    if state.get("passed") is False:
        n_enabled = len(enabled) or len(per_topic_accuracy)
        target = min(2, n_enabled)
        if len(gap_topics) < target:
            pass_threshold = quiz_config.get("pass_threshold", 1.0)
            order = {t["id"]: i for i, t in enumerate(enabled)}
            fill = _relative_weak_spots(
                per_topic_accuracy,
                pass_threshold,
                missed,
                order,
                already=set(gap_topics),
                needed=target - len(gap_topics),
            )
            if fill:
                gap_topics = gap_topics + fill
                used_fallback = True

    if not gap_topics:
        return {"gap_topics": [], "gap_summary": ""}

    wrong = _wrong_questions(questions, user_answers, set(gap_topics))
    gap_summary = llm.generate_text(
        _summary_prompt(wrong, gap_topics, names, relative=used_fallback)
    )

    return {"gap_topics": gap_topics, "gap_summary": gap_summary}
