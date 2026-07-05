"""save_attempt node — the graph's terminal node; persists the attempt to disk.

Reads state: attempt_number, score, passed, per_topic_accuracy, gap_topics,
    gap_summary, questions, user_answers, recommendations.
Writes state: nothing (its only effect is the attempt_N.json file).

Reached from both branches (congratulate -> save_attempt and
present_recommendations -> save_attempt). It writes a pretty-printed, UTF-8
JSON record of the attempt to attempts/attempt_{N}.json so `--history` and the
retake gap-bias (via load_config's `previous_gaps`) can read it back later.

Filesystem access is funneled through the keyword-only `attempts_dir`, and the
timestamp through `now`, so tests can point at a tmp_path and pin the clock.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from src.nodes.load_config import latest_attempt_number
from src.state import QuizState


def _wrong_questions(questions: list[dict], user_answers: list[int]) -> list[dict]:
    """Serialize every missed question as text (no raw option indices).

    A missing answer (list shorter than questions) counts as wrong and records a
    null `your_answer`. Each entry carries the question text, the user's chosen
    option text, the correct option text, and the topic_id.
    """
    wrong: list[dict] = []
    for i, question in enumerate(questions):
        answer = user_answers[i] if i < len(user_answers) else None
        if answer == question["correct_index"]:
            continue

        options = question["options"]
        your_text = (
            options[answer]
            if answer is not None and 0 <= answer < len(options)
            else None
        )
        wrong.append(
            {
                "topic_id": question["topic_id"],
                "question": question["question"],
                "your_answer": your_text,
                "correct_answer": options[question["correct_index"]],
            }
        )
    return wrong


def _attempt_number(state: QuizState, attempts_dir: str) -> int:
    """Resolve which attempt_N.json to write.

    Prefers the `attempt_number` load_config seeded into state; falls back to the
    next number after the highest file already on disk so sequential saves still
    increment when the state key is absent.
    """
    number = state.get("attempt_number")
    if isinstance(number, int) and number > 0:
        return number
    return latest_attempt_number(attempts_dir) + 1


def save_attempt_node(
    state: QuizState,
    *,
    attempts_dir: str = "attempts",
    now: datetime | None = None,
    verbose: bool = True,
) -> dict:
    """Persist this attempt to attempts/attempt_{N}.json and return nothing.

    Reads state: attempt_number, score, passed, per_topic_accuracy, gap_topics,
        gap_summary, questions, user_answers, recommendations, timer_enabled,
        time_limit_minutes, duration_seconds, timed_out.
    Writes state: nothing (side-effecting file write only).

    `attempts_dir` and `now` are keyword-only seams for tests; real runs use the
    repo's attempts/ directory and the wall clock. `verbose` gates the "saved"
    confirmation print; it defaults to True so the graph and CLI print as before,
    while the service layer passes verbose=False.
    """
    timestamp = (now or datetime.now()).isoformat()
    number = _attempt_number(state, attempts_dir)
    _timer_enabled = bool(state.get("timer_enabled", False))

    record = {
        "attempt_number": number,
        "timestamp": timestamp,
        "score": state.get("score", 0.0),
        "passed": bool(state.get("passed", False)),
        "per_topic_accuracy": state.get("per_topic_accuracy") or {},
        "gap_topics": state.get("gap_topics") or [],
        "gap_summary": state.get("gap_summary") or "",
        "wrong_questions": _wrong_questions(
            state.get("questions") or [], state.get("user_answers") or []
        ),
        "recommendations": state.get("recommendations") or [],
        # Timer metadata (neutral nulls when the quiz was untimed).
        "timer_enabled": _timer_enabled,
        "time_limit_minutes": (
            state.get("time_limit_minutes") if _timer_enabled else None
        ),
        "duration_seconds": state.get("duration_seconds"),
        "timed_out": bool(state.get("timed_out", False)),
    }

    directory = Path(attempts_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"attempt_{number}.json"
    path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if verbose:
        print(f"\n💾 Saved attempt #{number} to {path}")
    return {}
