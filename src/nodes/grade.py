"""grade node — scores the completed quiz and prints a results report.

Reads state: questions, user_answers, enabled_topics.
Writes state: score, per_topic_accuracy, passed.

Scoring is pure (`_score`); everything else is printing. The pass threshold
comes from the `quiz` block of topics.yaml, injected as `quiz_config` (tests
pass it directly; the real graph lets it default to loading topics.yaml).
"""

from __future__ import annotations

from src.config import load_config
from src.state import QuizState

# Option index -> letter for rendering answers back to the user.
_LETTERS = ("A", "B", "C", "D")


def _score(questions: list[dict], user_answers: list[int]) -> tuple[float, dict[str, float]]:
    """Compute overall score and per-topic accuracy.

    Returns (overall_fraction, {topic_id: fraction_correct}). Overall is 0.0 for
    an empty quiz. A user answer that is missing (list shorter than questions)
    counts as wrong.
    """
    total = len(questions)
    correct = 0
    per_topic_correct: dict[str, int] = {}
    per_topic_total: dict[str, int] = {}

    for i, question in enumerate(questions):
        topic_id = question["topic_id"]
        per_topic_total[topic_id] = per_topic_total.get(topic_id, 0) + 1
        answer = user_answers[i] if i < len(user_answers) else None
        if answer == question["correct_index"]:
            correct += 1
            per_topic_correct[topic_id] = per_topic_correct.get(topic_id, 0) + 1

    overall = correct / total if total else 0.0
    per_topic_accuracy = {
        topic_id: per_topic_correct.get(topic_id, 0) / count
        for topic_id, count in per_topic_total.items()
    }
    return overall, per_topic_accuracy


def _print_report(
    questions: list[dict],
    user_answers: list[int],
    score: float,
    per_topic_accuracy: dict[str, float],
    names: dict[str, str],
    passed: bool,
    pass_threshold: float,
) -> None:
    """Print the overall/per-topic table and a rundown of every wrong answer."""
    total = len(questions)
    correct = round(score * total)

    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)
    print(
        f"Overall: {correct}/{total}  ({score:.0%})  "
        f"— {'PASS' if passed else 'FAIL'} "
        f"(threshold {pass_threshold:.0%})"
    )

    print("\nPer-topic breakdown:")
    per_topic_total: dict[str, int] = {}
    per_topic_correct: dict[str, int] = {}
    for i, question in enumerate(questions):
        tid = question["topic_id"]
        per_topic_total[tid] = per_topic_total.get(tid, 0) + 1
        answer = user_answers[i] if i < len(user_answers) else None
        if answer == question["correct_index"]:
            per_topic_correct[tid] = per_topic_correct.get(tid, 0) + 1

    for tid in per_topic_total:
        got = per_topic_correct.get(tid, 0)
        count = per_topic_total[tid]
        acc = per_topic_accuracy[tid]
        name = names.get(tid, tid)
        print(f"  {acc:>4.0%}  ({got}/{count})  {name}")

    wrong = [
        (i, q) for i, q in enumerate(questions)
        if (user_answers[i] if i < len(user_answers) else None) != q["correct_index"]
    ]
    if wrong:
        print("\nReview — questions you missed:")
        for i, question in wrong:
            answer = user_answers[i] if i < len(user_answers) else None
            your = (
                f"{_LETTERS[answer]}) {question['options'][answer]}"
                if answer is not None and 0 <= answer < len(_LETTERS)
                else "(no answer)"
            )
            correct_idx = question["correct_index"]
            right = f"{_LETTERS[correct_idx]}) {question['options'][correct_idx]}"
            print(f"\n  Q{i + 1}. {question['question']}")
            print(f"    Your answer:    {your}")
            print(f"    Correct answer: {right}")
            print(f"    Why: {question['explanation']}")


def grade_node(
    state: QuizState, *, quiz_config: dict | None = None, verbose: bool = True
) -> dict:
    """Score the quiz, print a report, and flag pass/fail.

    Reads state: questions, user_answers, enabled_topics.
    Writes state: score, per_topic_accuracy, passed.

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies
    pass_threshold; it defaults to loading topics.yaml so the graph can call the
    node with just `state`, while tests inject a config.

    `verbose` gates the printed results report. It defaults to True so the graph
    and CLI print exactly as before; the service layer passes verbose=False to
    keep request/response output clean (it renders results itself).
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]
    pass_threshold = quiz_config["pass_threshold"]

    questions = state["questions"]
    user_answers = state.get("user_answers") or []
    names = {t["id"]: t["name"] for t in state.get("enabled_topics") or []}

    score, per_topic_accuracy = _score(questions, user_answers)
    passed = score >= pass_threshold

    if verbose:
        _print_report(
            questions,
            user_answers,
            score,
            per_topic_accuracy,
            names,
            passed,
            pass_threshold,
        )

    return {
        "score": score,
        "per_topic_accuracy": per_topic_accuracy,
        "passed": passed,
    }
