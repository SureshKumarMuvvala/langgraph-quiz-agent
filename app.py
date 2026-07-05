"""Streamlit web UI for the LangGraph Quiz Agent.

A thin rendering shell over ``QuizService`` (src/service.py): the UI talks ONLY
to the service — never to the nodes or the graph directly — and all non-trivial
logic lives in ``src/ui_helpers.py`` so it stays unit-testable. Run with::

    uv run streamlit run app.py

Screens driven by ``st.session_state["view"]``: HOME/START (lean summary +
start), COURSE PROGRESS (grouped read-only topic checklist), QUIZ (one question
at a time), RESULTS (score, per-topic accuracy, wrong-answer review, study
plan), and HISTORY (past attempts + score trend). The sidebar carries the
Home / Course progress / History nav plus a global ⚙️ Settings provider
selector.
"""

from __future__ import annotations

import streamlit as st

from src import llm, ui_helpers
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


def _default_provider() -> str:
    """Resolve the initial provider from the existing precedence (env / topics.yaml).

    Never duplicates the resolution logic — defers to ``src.llm``; falls back to
    the anthropic default if resolution somehow raises so the UI always loads.
    """
    try:
        return llm.resolve_provider()
    except Exception:  # noqa: BLE001 — a bad config must not break page load
        return "anthropic"


def _init_state() -> None:
    """Seed the session_state keys the views rely on, once per session."""
    st.session_state.setdefault("view", "start")
    st.session_state.setdefault("provider", _default_provider())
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
def _render_settings() -> None:
    """Global ⚙️ Settings: the persistent LLM-provider selector.

    The choice lives in ``st.session_state.provider`` so it survives page
    switches, and is passed to ``start_quiz`` only when the NEXT quiz starts —
    changing it mid-quiz never touches the in-flight session.
    """
    st.divider()
    st.subheader("⚙️ Settings")
    provider = st.selectbox(
        "LLM provider",
        PROVIDERS,
        index=PROVIDERS.index(st.session_state.provider),
        key="provider_select",
    )
    st.session_state.provider = provider
    st.caption(ui_helpers.PROVIDER_CAPTIONS[provider])

    warning = llm.missing_key_message(provider)
    if warning:
        st.caption(f"⚠️ {warning}")

    quiz_in_progress = st.session_state.view == "quiz" and st.session_state.session_id
    if quiz_in_progress:
        st.caption("Applies to your next quiz.")


def _render_sidebar() -> None:
    """Global navigation (Home / Course progress / History) plus Settings."""
    with st.sidebar:
        st.header("LangGraph Quiz")
        if st.button("🏠 Home", use_container_width=True):
            _reset_quiz()
            st.session_state.view = "start"
            st.rerun()
        if st.button("📚 Course progress", use_container_width=True):
            st.session_state.view = "progress"
            st.rerun()
        if st.button("📊 History", use_container_width=True):
            st.session_state.view = "history"
            st.rerun()

        _render_settings()


# --------------------------------------------------------------------------- #
# COURSE PROGRESS
# --------------------------------------------------------------------------- #
def _render_topic_group(header: str, rows: list[dict], icon: str) -> None:
    """Render one grouped section of the progress checklist."""
    st.subheader(f"{header} ({len(rows)})")
    if not rows:
        st.caption("— none —")
        return
    for row in rows:
        st.markdown(f"{icon} **{row['id']}** — {row['name']}")


def _render_progress() -> None:
    """COURSE PROGRESS: read-only completion bar + grouped topic checklist.

    Flags come from topics.yaml (flipped in the file as the course progresses);
    this page never writes them.
    """
    st.title("📚 Course progress")
    st.caption(
        "Topics are flagged `completed: true` in topics.yaml as the course "
        "progresses — this view is read-only."
    )
    try:
        config = load_config()
    except Exception as exc:  # noqa: BLE001 — surface config problems, not traces
        st.error(ui_helpers.friendly_error(exc))
        return

    done, total = ui_helpers.completion_stats(config)
    pct = ui_helpers.completion_percent(config)
    st.progress(
        done / total if total else 0.0,
        text=f"{done} of {total} topics completed ({pct}%)",
    )

    completed, not_covered = ui_helpers.topic_groups(config)
    _render_topic_group("✅ Completed", completed, "✅")
    _render_topic_group("⬜ Not yet covered", not_covered, "⬜")


# --------------------------------------------------------------------------- #
# HOME / START
# --------------------------------------------------------------------------- #
def _render_start() -> None:
    """HOME: title, one-line summary, latest score, and the start button."""
    st.title("🧠 LangGraph Quiz Agent")
    st.caption(
        "Quiz yourself on the LangGraph topics you've completed. Score below "
        f"{PASS_THRESHOLD:.0%} and you'll get a targeted study plan."
    )

    try:
        config = load_config()
    except Exception as exc:  # noqa: BLE001 — surface config problems, not traces
        st.error(ui_helpers.friendly_error(exc))
    else:
        st.caption(ui_helpers.progress_summary(config))

    try:
        latest = ui_helpers.latest_score(_service().history())
    except Exception:  # noqa: BLE001 — a history read must not block starting a quiz
        latest = None
    if latest is not None:
        st.metric("Latest score", f"{latest:.0%}")

    if st.button("Start quiz", type="primary"):
        provider = st.session_state.provider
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
            # Present only when the backend timer is enabled; carries the SERVER
            # deadline the countdown derives from (never a locally computed one).
            "timer": payload.get("timer"),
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
    """Grade the accumulated answers via the service and move to the results view.

    Unanswered slots are sent as ``None`` (not a default option 0) so the service
    counts them wrong instead of possibly crediting a stray correct answer.
    """
    total = len(st.session_state.questions)
    answers = ui_helpers.answers_to_option_list(st.session_state.answers, total)
    try:
        with st.spinner("Grading and building your study plan..."):
            results = _service().submit_answers(st.session_state.session_id, answers)
    except Exception as exc:  # noqa: BLE001 — friendly error, no stack trace
        st.error(ui_helpers.friendly_error(exc))
        return
    st.session_state.results = results
    st.session_state.view = "results"
    st.rerun()


def _auto_submit_quiz() -> None:
    """Time's-up path: grade whatever answers exist so far via ``auto_submit``.

    Called from the countdown fragment when the SERVER deadline is reached. The
    partial answer map is flattened (unanswered -> ``None`` -> wrong) and the
    service forces ``timed_out=True``. Routes to results with an app-scoped rerun
    so the whole page leaves the quiz view (a fragment-scoped rerun would not).
    """
    total = len(st.session_state.questions)
    answers = ui_helpers.answers_to_option_list(st.session_state.answers, total)
    try:
        results = _service().auto_submit(st.session_state.session_id, answers)
    except Exception as exc:  # noqa: BLE001 — friendly error, no stack trace
        st.error(ui_helpers.friendly_error(exc))
        return
    st.session_state.results = results
    st.session_state.view = "results"
    st.rerun(scope="app")


@st.fragment(run_every="1s")
def _render_countdown() -> None:
    """Live countdown header — reruns every 1s in ISOLATION from the quiz form.

    ``@st.fragment(run_every="1s")`` (Streamlit ≥1.37; installed 1.58) reruns ONLY
    this function each second, so the ticking clock never resets the user's
    current radio selection or re-renders the whole quiz. The remaining time is
    recomputed from the server ``deadline_utc_iso`` every tick, so a refresh or
    rerun glitch can't extend it. Under 2 minutes it flips to warning styling; at
    zero it auto-submits whatever has been answered.
    """
    timer = st.session_state.start_meta.get("timer") or {}
    if not timer.get("enabled"):
        return

    remaining = ui_helpers.seconds_remaining(timer["deadline_utc_iso"])
    if remaining <= 0:
        _auto_submit_quiz()
        return

    label = f"⏱ {ui_helpers.format_countdown(remaining)} remaining"
    if ui_helpers.countdown_is_warning(remaining):
        st.warning(f"{label} — hurry!")
    else:
        st.markdown(f"### {label}")


def _render_quiz() -> None:
    """QUIZ: one question at a time with progress, navigation, and submission."""
    questions = st.session_state.questions
    total = len(questions)
    if total == 0:
        st.info("No quiz in progress. Head to Home to start one.")
        return

    # Live countdown header (only when the backend timer is enabled). Rendered
    # before the form and in its own fragment so its 1s reruns don't disturb the
    # question widgets.
    if (st.session_state.start_meta.get("timer") or {}).get("enabled"):
        _render_countdown()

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

    # Timer summary (only when the quiz was timed). A timed-out run gets a clear
    # auto-submit banner plus a TIMED OUT badge on the time-taken line.
    if results.get("timer_enabled"):
        if results.get("timed_out"):
            st.warning(
                "⏰ **Time's up — your quiz was submitted automatically.** "
                "Unanswered questions were marked wrong."
            )
        duration = results.get("duration_seconds")
        limit = results.get("time_limit_minutes")
        if duration is not None:
            badge = " · ⏰ TIMED OUT" if results.get("timed_out") else ""
            st.caption(
                f"⏱ Time taken: {ui_helpers.format_countdown(duration)} "
                f"(limit {limit} min){badge}"
            )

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
        search_errors = results.get("search_errors") or []

        st.subheader("🎬 Recommended videos")
        if videos:
            _render_rec_cards(videos, names)
        else:
            st.info(ui_helpers.recommendation_notice("video", search_errors))

        st.subheader("📄 Recommended articles")
        if articles:
            _render_rec_cards(articles, names)
        else:
            st.info(ui_helpers.recommendation_notice("article", search_errors))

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
    elif view == "progress":
        _render_progress()
    else:
        _render_start()


main()
