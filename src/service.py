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

    def __init__(self) -> None:
        # session_id -> full QuizState (INCLUDING the answer key). Never exposed
        # to callers directly; start_quiz returns a sanitized view.
        self._sessions: dict[str, QuizState] = {}

    def start_quiz(self, provider: str | None = None) -> dict:
        """Phase 1: build a quiz and return it stripped of the answer key.

        Sets the LLM provider override when given, then runs load_config and
        generate_quiz (the same node functions the graph uses), threading state
        between them. The full state — including questions WITH their answer key —
        is stashed under a fresh uuid4 session_id for ``submit_answers`` to resume.

        Returns a dict with session_id, attempt_number, enabled_topics,
        previous_gaps, and questions that have had ``correct_index`` and
        ``explanation`` removed so a browser user cannot read the answers.
        """
        if provider is not None:
            llm.set_provider(provider)

        state: QuizState = {"recommendations": []}
        state.update(load_config_node(state))
        state.update(generate_quiz_node(state))

        session_id = uuid.uuid4().hex
        self._sessions[session_id] = state

        return {
            "session_id": session_id,
            "attempt_number": state["attempt_number"],
            "questions": [_public_question(q) for q in state["questions"]],
            "enabled_topics": state["enabled_topics"],
            "previous_gaps": state.get("previous_gaps") or [],
        }

    def submit_answers(self, session_id: str, answers: list[int]) -> dict:
        """Phase 2: grade the submitted answers and finish the flow.

        Validates that ``answers`` has one option index (0-3) per question, injects
        them into the stored state, then runs the SAME nodes the graph runs:
        grade, then — only on a failing score — analyze_gaps plus the two search
        nodes (whose recommendations are concatenated exactly as the graph's
        reducer would) and present_recommendations, and finally save_attempt. All
        printing nodes run with verbose=False so the service path stays quiet.

        Returns the complete result: score, passed, per_topic_accuracy,
        gap_topics, gap_summary, wrong_questions (now WITH correct answer text and
        explanation), recommendations, search_errors (any failed search backends),
        and attempt_number.

        Raises:
            KeyError: if session_id is unknown.
            ValueError: if answers has the wrong length or an out-of-range index.
        """
        if session_id not in self._sessions:
            raise KeyError(f"Unknown session_id: {session_id!r}")

        state = self._sessions[session_id]
        questions = state["questions"]

        if len(answers) != len(questions):
            raise ValueError(
                f"Expected {len(questions)} answers, got {len(answers)}."
            )
        for i, answer in enumerate(answers):
            if not isinstance(answer, int) or not 0 <= answer <= 3:
                raise ValueError(
                    f"Answer {i} ({answer!r}) must be an option index 0-3."
                )

        state["user_answers"] = list(answers)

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

        return {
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

    def history(self) -> list[dict]:
        """Return every persisted attempt, oldest first.

        Thin pass-through to the same attempt-file parser the ``--history`` CLI
        uses, so the two views never diverge.
        """
        from main import load_attempts

        return load_attempts()
