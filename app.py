"""Streamlit web UI for the LangGraph Quiz Agent.

A thin rendering shell over ``QuizService`` (src/service.py): the UI talks ONLY
to the service — never to the nodes or the graph directly — and all non-trivial
logic lives in ``src/ui_helpers.py`` so it stays unit-testable. Run with::

    uv run streamlit run app.py

Four screens, driven by ``st.session_state["view"]``: HOME/START (course
progress + provider + start), QUIZ (one question at a time), RESULTS (score,
per-topic accuracy, wrong-answer review, study plan), and HISTORY (past
attempts + score trend).
"""

from __future__ import annotations

import streamlit as st

from src import ui_helpers
from src.config import enabled_topics, load_config
from src.service import QuizService

PASS_THRESHOLD = ui_helpers.PASS_THRESHOLD
PROVIDERS = ("anthropic", "openai")


# --------------------------------------------------------------------------- #
# Session-state plumbing
# --------------------------------------------------------------------------- #
def _service() -> QuizService:
    """Return the per-session QuizService, creating it once and reusing it.

    Kept in session_state (not a module global) so each browser session — and
    each test's AppTest run — gets its own service holding its own quiz sessions.
    """
    if "service" not in st.session_state:
        st.session_state.service = QuizService()
    return st.session_state.service


def _init_state() -> None:
    """Seed the session_state keys the views rely on, once per session."""
    st.session_state.setdefault("view", "start")
    st.session_state.setdefault("provider", "anthropic")
    st.session_state.setdefault("session_id", None)
    st.session_state.setdefault("questions", [])
    st.session_state.setdefault("answers", {})
    st.session_state.setdefault("q_index", 0)
    st.session_state.setdefault("start_meta", {})
    st.session_state.setdefault("results", None)


def _reset_quiz() -> None:
    """Clear any in-flight quiz so a retake starts a fresh session."""
    st.session_state.session_id = None
    st.session_state.questions = []
    st.session_state.answers = {}
    st.session_state.q_index = 0
    st.session_state.start_meta = {}
    st.session_state.results = None


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
def _render_sidebar() -> None:
    """Global navigation: jump home (new quiz) or to the history view."""
    with st.sidebar:
        st.header("LangGraph Quiz")
        if st.button("🏠 Home", use_container_width=True):
            _reset_quiz()
            st.session_state.view = "start"
            st.rerun()
        if st.button("📊 History", use_container_width=True):
            st.session_state.view = "history"
            st.rerun()


# --------------------------------------------------------------------------- #
# HOME / START
# --------------------------------------------------------------------------- #
def _render_progress_panel() -> None:
    """Read-only course-progress panel from topics.yaml (flags flipped in file)."""
    st.subheader("Course progress")
    try:
        config = load_config()
    except Exception as exc:  # noqa: BLE001 — surface config problems, not traces
        st.error(ui_helpers.friendly_error(exc))
        return

    done, total = ui_helpers.completion_stats(config)
    st.progress(done / total if total else 0.0, text=f"{done} of {total} topics completed")
    for row in ui_helpers.topic_rows(config):
        icon = "✅" if row["completed"] else "⬜"
        st.markdown(f"{icon} **{row['id']}** — {row['name']}")


def _render_start() -> None:
    """HOME: title, progress panel, provider selector, and the start button."""
    st.title("🧠 LangGraph Quiz Agent")
    st.caption(
        "Quiz yourself on the LangGraph topics you've completed. Score below "
        f"{PASS_THRESHOLD:.0%} and you'll get a targeted study plan."
    )

    _render_progress_panel()

    st.subheader("Start a new quiz")
    provider = st.radio(
        "LLM provider",
        PROVIDERS,
        index=PROVIDERS.index(st.session_state.provider),
        captions=[ui_helpers.PROVIDER_CAPTIONS[p] for p in PROVIDERS],
        horizontal=True,
    )
    st.session_state.provider = provider

    if st.button("Start quiz", type="primary"):
        try:
            with st.spinner("Generating 20 questions..."):
                payload = _service().start_quiz(provider)
        except Exception as exc:  # noqa: BLE001 — friendly error, no stack trace
            st.error(ui_helpers.friendly_error(exc))
            return

        st.session_state.session_id = payload["session_id"]
        st.session_state.questions = payload["questions"]
        st.session_state.answers = {}
        st.session_state.q_index = 0
        st.session_state.start_meta = {
            "attempt_number": payload["attempt_number"],
            "enabled_topics": payload["enabled_topics"],
            "previous_gaps": payload["previous_gaps"],
        }
        st.session_state.view = "quiz"
        st.rerun()


# --------------------------------------------------------------------------- #
# QUIZ
# --------------------------------------------------------------------------- #
def _render_question_body(question: dict) -> None:
    """Render question text, routing fenced code snippets through st.code."""
    for kind, content in ui_helpers.split_code_segments(question.get("question", "")):
        if kind == "code":
            st.code(content)
        else:
            st.markdown(content)


def _submit_quiz() -> None:
    """Grade the accumulated answers via the service and move to the results view."""
    total = len(st.session_state.questions)
    answers = ui_helpers.answers_to_list(st.session_state.answers, total)
    try:
        with st.spinner("Grading and building your study plan..."):
            results = _service().submit_answers(st.session_state.session_id, answers)
    except Exception as exc:  # noqa: BLE001 — friendly error, no stack trace
        st.error(ui_helpers.friendly_error(exc))
        return
    st.session_state.results = results
    st.session_state.view = "results"
    st.rerun()


def _render_quiz() -> None:
    """QUIZ: one question at a time with progress, navigation, and submission."""
    questions = st.session_state.questions
    total = len(questions)
    if total == 0:
        st.info("No quiz in progress. Head to Home to start one.")
        return

    answered = ui_helpers.answered_count(st.session_state.answers)
    idx = st.session_state.q_index
    st.progress(answered / total, text=f"Question {idx + 1} of {total} · {answered} answered")

    question = questions[idx]
    st.caption(f"Topic: `{question.get('topic_id', '')}`  ·  {question.get('difficulty', '')}")
    _render_question_body(question)

    options = question.get("options", [])
    current = st.session_state.answers.get(idx)
    choice = st.radio(
        "Choose your answer:",
        options=list(range(len(options))),
        format_func=lambda i: options[i],
        index=current if current is not None else None,
        key=f"radio_{idx}",
    )
    if choice is not None:
        st.session_state.answers[idx] = choice

    prev_col, next_col = st.columns(2)
    with prev_col:
        if st.button("⬅️ Previous", disabled=idx == 0, use_container_width=True):
            st.session_state.q_index = max(0, idx - 1)
            st.rerun()
    with next_col:
        if st.button("Next ➡️", disabled=idx >= total - 1, use_container_width=True):
            st.session_state.q_index = min(total - 1, idx + 1)
            st.rerun()

    st.divider()
    if ui_helpers.all_answered(st.session_state.answers, total):
        if st.button("✅ Submit quiz", type="primary", use_container_width=True):
            _submit_quiz()
    else:
        remaining = total - answered
        st.warning(f"Answer all questions to submit — {remaining} still unanswered.")
        with st.expander("Submit anyway (unanswered count as wrong)"):
            if st.button("Submit incomplete quiz"):
                _submit_quiz()


# --------------------------------------------------------------------------- #
# RESULTS
# --------------------------------------------------------------------------- #
def _render_rec_cards(recs: list[dict], names: dict[str, str]) -> None:
    """Render each recommendation (video or article) as a bordered card."""
    for rec in recs:
        with st.container(border=True):
            title = rec.get("title", "Untitled")
            url = rec.get("url", "")
            st.markdown(f"**[{title}]({url})**" if url else f"**{title}**")
            channel = rec.get("channel")
            if channel:
                st.caption(f"📺 {channel}")
            topic_name = names.get(rec.get("gap_topic_id", ""), rec.get("gap_topic_id", ""))
            st.write(rec.get("why", ""))
            st.caption(f"Targets gap: {topic_name}")


def _render_results() -> None:
    """RESULTS: score, per-topic accuracy, wrong-answer review, and study plan."""
    results = st.session_state.results
    if not results:
        st.info("No results yet. Head to Home to take a quiz.")
        return

    st.title("Your results")
    score = results["score"]
    passed = results["passed"]

    col_score, col_banner = st.columns([1, 2])
    with col_score:
        st.metric("Score", f"{score:.0%}")
    with col_banner:
        if passed:
            st.success(f"🎉 PASSED — above the {PASS_THRESHOLD:.0%} threshold!")
        else:
            st.error(f"📉 FAILED — below the {PASS_THRESHOLD:.0%} threshold.")

    enabled = st.session_state.start_meta.get("enabled_topics", [])
    names = {t["id"]: t.get("name", t["id"]) for t in enabled}
    gap_topics = results.get("gap_topics") or []

    st.subheader("Per-topic accuracy")
    rows = ui_helpers.per_topic_rows(results["per_topic_accuracy"], enabled, gap_topics)
    if rows:
        st.bar_chart({r["name"]: r["accuracy"] for r in rows})
        for r in rows:
            flag = " ⚠️ gap" if r["is_gap"] else ""
            st.progress(r["accuracy"], text=f"{r['name']} — {r['accuracy']:.0%}{flag}")

    wrong = results.get("wrong_questions") or []
    with st.expander(f"Review wrong answers ({len(wrong)})"):
        if not wrong:
            st.write("No wrong answers — nice work!")
        for wq in wrong:
            st.markdown(f"**{wq['question']}**  \n_Topic: {wq['topic_id']}_")
            st.write(f"Your answer: {wq.get('your_answer') or '_(unanswered)_'}")
            st.write(f"Correct answer: **{wq['correct_answer']}**")
            st.caption(wq.get("explanation", ""))
            st.divider()

    if not passed:
        gap_summary = results.get("gap_summary") or ""
        if gap_summary:
            st.info(f"**What to focus on:** {gap_summary}")

        videos, articles = ui_helpers.split_recommendations(
            results.get("recommendations") or []
        )
        st.subheader("🎬 Recommended videos")
        _render_rec_cards(videos, names)
        st.subheader("📄 Recommended articles")
        _render_rec_cards(articles, names)

    retake_col, history_col = st.columns(2)
    with retake_col:
        if st.button("🔁 Retake quiz", use_container_width=True):
            _reset_quiz()
            st.session_state.view = "start"
            st.rerun()
    with history_col:
        if st.button("📊 View history", use_container_width=True):
            st.session_state.view = "history"
            st.rerun()


# --------------------------------------------------------------------------- #
# HISTORY
# --------------------------------------------------------------------------- #
def _render_history() -> None:
    """HISTORY: table of past attempts plus a score-over-attempts line chart."""
    st.title("📊 Attempt history")
    try:
        attempts = _service().history()
    except Exception as exc:  # noqa: BLE001 — friendly error, no stack trace
        st.error(ui_helpers.friendly_error(exc))
        return

    if not attempts:
        st.info("No attempts yet — take a quiz from the Home screen.")
        return

    st.dataframe(ui_helpers.history_rows(attempts), use_container_width=True)
    st.subheader("Score trend")
    st.line_chart(ui_helpers.history_scores(attempts))


# --------------------------------------------------------------------------- #
# Entrypoint
# --------------------------------------------------------------------------- #
def main() -> None:
    """Configure the page, seed state, and dispatch to the active view."""
    st.set_page_config(page_title="LangGraph Quiz Agent", page_icon="🧠")
    _init_state()
    _render_sidebar()

    view = st.session_state.view
    if view == "quiz":
        _render_quiz()
    elif view == "results":
        _render_results()
    elif view == "history":
        _render_history()
    else:
        _render_start()


main()
