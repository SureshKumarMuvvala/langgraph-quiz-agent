"""Service layer — a UI-friendly facade over the quiz nodes.

Relationship to the graph
==========================
The LangGraph StateGraph in ``src/graph.py`` remains the canonical architecture:
it is the one true wiring of the quiz flow (and the demo mermaid diagram). It is
built for a single, uninterrupted run driven by a blocking terminal
(``administer_test`` calls ``input()``), which a request/response web UI cannot
use. ``QuizService`` is a thin orchestration facade that calls the SAME node
functions the graph calls — never duplicating their logic — but splits one run
into two UI-friendly phases: ``start_quiz`` (load_config + generate_quiz) hands
the questions to the browser, and ``submit_answers`` (grade -> analyze/search ->
save) resumes once the user's answers arrive. Nodes print in ``verbose`` mode for
the CLI; the service calls them with ``verbose=False`` and renders results
itself, so terminal output is unchanged and the graph stays authoritative.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable

from src import llm
from src.nodes.analyze_gaps import analyze_gaps_node
from src.nodes.congratulate import congratulate_node
from src.nodes.generate_quiz import generate_quiz_node
from src.nodes.grade import grade_node
from src.nodes.load_config import load_config_node
from src.nodes.present_recommendations import present_recommendations_node
from src.nodes.save_attempt import save_attempt_node
from src.nodes.search_articles import search_articles_node
from src.nodes.search_youtube import search_youtube_node
from src.state import QuizState

# Keys stripped from questions before they reach the browser: a devtools user
# could otherwise read the answer key straight out of the response payload.
_SECRET_QUESTION_KEYS = ("correct_index", "explanation")

# Option index -> letter, for rendering answers back in results.
_LETTERS = ("A", "B", "C", "D")


def _public_question(question: dict) -> dict:
    """Copy a question with the answer key removed (safe to send to a browser)."""
    return {k: v for k, v in question.items() if k not in _SECRET_QUESTION_KEYS}


def _wrong_questions(questions: list[dict], user_answers: list[int]) -> list[dict]:
    """Missed questions with the correct answer text AND explanation revealed.

    Now that the quiz is graded it is safe to expose the answer key. A missing
    answer (list shorter than questions) counts as wrong with a null your_answer.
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
        correct_idx = question["correct_index"]
        wrong.append(
            {
                "topic_id": question["topic_id"],
                "question": question["question"],
                "your_answer": your_text,
                "correct_answer": options[correct_idx],
                "correct_letter": _LETTERS[correct_idx],
                "explanation": question["explanation"],
            }
        )
    return wrong


class QuizService:
    """Two-phase, UI-friendly orchestration over the quiz nodes.

    A single ``QuizService`` instance holds all in-flight sessions in memory. Call
    ``start_quiz`` to generate a quiz and get a ``session_id``, then
    ``submit_answers`` with that id once the user has answered. ``history`` reads
    the persisted attempt files. Nothing here talks to the graph — UI code should
    talk ONLY to this class, never to the nodes or the graph directly.
    """

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        # session_id -> full QuizState (INCLUDING the answer key). Never exposed
        # to callers directly; start_quiz returns a sanitized view.
        self._sessions: dict[str, QuizState] = {}
        # session_id -> {"started_at", "deadline"} (aware UTC) for timed quizzes.
        self._timers: dict[str, dict] = {}
        # Clock seam: real runs use the wall clock (UTC); tests inject a pinned
        # or advanceable callable so timeout math is deterministic without sleeps.
        self._now = now or (lambda: datetime.now(timezone.utc))

    def start_quiz(self, provider: str | None = None) -> dict:
        """Phase 1: build a quiz and return it stripped of the answer key.

        Sets the LLM provider override when given, then runs load_config and
        generate_quiz (the same node functions the graph uses), threading state
        between them. The full state — including questions WITH their answer key —
        is stashed under a fresh uuid4 session_id for ``submit_answers`` to resume.

        Returns a dict with session_id, attempt_number, enabled_topics,
        previous_gaps, and questions that have had ``correct_index`` and
        ``explanation`` removed so a browser user cannot read the answers. When
        the backend timer (``quiz.timer.enabled`` in topics.yaml) is on, the
        session records an authoritative ``started_at``/``deadline`` and the
        payload gains a ``timer`` block ({enabled, minutes, deadline_utc_iso,
        seconds_remaining}) so the UI counts down from the SERVER deadline and
        never computes policy itself. When the timer is off there is no ``timer``
        key at all — the payload is byte-for-byte the pre-timer shape.
        """
        if provider is not None:
            llm.set_provider(provider)

        state: QuizState = {"recommendations": []}
        state.update(load_config_node(state))
        state.update(generate_quiz_node(state))

        session_id = uuid.uuid4().hex
        self._sessions[session_id] = state

        payload = {
            "session_id": session_id,
            "attempt_number": state["attempt_number"],
            "questions": [_public_question(q) for q in state["questions"]],
            "enabled_topics": state["enabled_topics"],
            "previous_gaps": state.get("previous_gaps") or [],
        }

        if state.get("timer_enabled"):
            minutes = int(state["time_limit_minutes"])
            started_at = self._now()
            deadline = started_at + timedelta(minutes=minutes)
            self._timers[session_id] = {
                "started_at": started_at,
                "deadline": deadline,
            }
            payload["timer"] = {
                "enabled": True,
                "minutes": minutes,
                "deadline_utc_iso": deadline.isoformat(),
                "seconds_remaining": max(
                    0, int((deadline - started_at).total_seconds())
                ),
            }

        return payload

    def submit_answers(self, session_id: str, answers: list[int | None]) -> dict:
        """Phase 2: grade the submitted answers and finish the flow.

        Validates that ``answers`` has one entry per question — each an option
        index (0-3) or ``None`` for a question the user left unanswered — injects
        them into the stored state, then runs the SAME nodes the graph runs:
        grade, then — only on a failing score — analyze_gaps plus the two search
        nodes (whose recommendations are concatenated exactly as the graph's
        reducer would) and present_recommendations, and finally save_attempt. All
        printing nodes run with verbose=False so the service path stays quiet.

        For a timed quiz the elapsed time is measured against the session deadline:
        if now is past ``deadline + grace_seconds`` the submission is flagged
        ``timed_out`` (still graded — answered questions score normally, ``None``
        answers count as wrong). See ``auto_submit`` for the clock-hit-zero path.

        Returns the complete result: score, passed, per_topic_accuracy,
        gap_topics, gap_summary, wrong_questions (now WITH correct answer text and
        explanation), recommendations, search_errors (any failed search backends),
        attempt_number, and — only when the timer was enabled — timer_enabled,
        timed_out, duration_seconds, time_limit_minutes.

        Raises:
            KeyError: if session_id is unknown.
            ValueError: if answers has the wrong length or an out-of-range value.
        """
        state = self._require_session(session_id)
        answers = self._validate_answers(state["questions"], answers)
        return self._finish(session_id, state, answers, forced_timeout=False)

    def auto_submit(self, session_id: str, answers: list[int | None]) -> dict:
        """Clock-hit-zero submission: grade whatever answers exist, timed_out=True.

        The UI calls this when the live countdown reaches zero, passing the
        answers accumulated so far. Any missing slots (a partial list) are padded
        with ``None`` and count as wrong. The result shape is identical to
        ``submit_answers`` but ``timed_out`` is forced True regardless of the
        exact clock reading.

        Raises:
            KeyError: if session_id is unknown.
            ValueError: if an answer value is out of range.
        """
        state = self._require_session(session_id)
        answers = self._validate_answers(
            state["questions"], answers, allow_partial=True
        )
        return self._finish(session_id, state, answers, forced_timeout=True)

    # -- internals ---------------------------------------------------------

    def _require_session(self, session_id: str) -> QuizState:
        """Return the stored state for ``session_id`` or raise KeyError."""
        if session_id not in self._sessions:
            raise KeyError(f"Unknown session_id: {session_id!r}")
        return self._sessions[session_id]

    @staticmethod
    def _validate_answers(
        questions: list[dict],
        answers: list[int | None],
        *,
        allow_partial: bool = False,
    ) -> list[int | None]:
        """Validate + normalize the answer list to one entry per question.

        Each entry must be an option index 0-3 or ``None`` (unanswered). With
        ``allow_partial`` (auto-submit), a short list is padded with ``None`` and
        a long one is truncated; otherwise the length must match exactly.
        """
        total = len(questions)
        answers = list(answers)
        if allow_partial:
            answers = answers[:total] + [None] * (total - len(answers))
        elif len(answers) != total:
            raise ValueError(f"Expected {total} answers, got {len(answers)}.")

        for i, answer in enumerate(answers):
            if answer is None:
                continue
            if isinstance(answer, bool) or not isinstance(answer, int) or not 0 <= answer <= 3:
                raise ValueError(
                    f"Answer {i} ({answer!r}) must be an option index 0-3 or None."
                )
        return answers

    def _finish(
        self,
        session_id: str,
        state: QuizState,
        answers: list[int | None],
        *,
        forced_timeout: bool,
    ) -> dict:
        """Grade + persist a submission; shared by submit_answers and auto_submit."""
        questions = state["questions"]
        state["user_answers"] = list(answers)

        timer = self._timers.get(session_id)
        if timer is not None:
            now = self._now()
            grace = int(state.get("timer_grace_seconds") or 0)
            late = now > timer["deadline"] + timedelta(seconds=grace)
            state["duration_seconds"] = max(
                0, int((now - timer["started_at"]).total_seconds())
            )
            state["timed_out"] = bool(forced_timeout or late)

        state.update(grade_node(state, verbose=False))

        if state["passed"]:
            congratulate_node(state, verbose=False)
        else:
            state.update(analyze_gaps_node(state))
            # Reproduce the graph's operator.add reducers by hand: concatenate
            # each parallel search node's recommendations AND any search_errors.
            youtube = search_youtube_node(state)
            articles = search_articles_node(state)
            state["recommendations"] = (
                youtube["recommendations"] + articles["recommendations"]
            )
            state["search_errors"] = (
                youtube.get("search_errors", []) + articles.get("search_errors", [])
            )
            present_recommendations_node(state, verbose=False)

        save_attempt_node(state, verbose=False)

        result = {
            "attempt_number": state["attempt_number"],
            "score": state["score"],
            "passed": state["passed"],
            "per_topic_accuracy": state["per_topic_accuracy"],
            "gap_topics": state.get("gap_topics") or [],
            "gap_summary": state.get("gap_summary") or "",
            "wrong_questions": _wrong_questions(questions, state["user_answers"]),
            "recommendations": state.get("recommendations") or [],
            "search_errors": state.get("search_errors") or [],
        }
        if timer is not None:
            result["timer_enabled"] = True
            result["timed_out"] = state["timed_out"]
            result["duration_seconds"] = state["duration_seconds"]
            result["time_limit_minutes"] = int(state["time_limit_minutes"])
        return result

    def history(self) -> list[dict]:
        """Return every persisted attempt, oldest first.

        Thin pass-through to the same attempt-file parser the ``--history`` CLI
        uses, so the two views never diverge.
        """
        from main import load_attempts

        return load_attempts()
