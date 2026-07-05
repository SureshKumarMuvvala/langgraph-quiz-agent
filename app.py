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

from src import llm, ui_helpers, ui_theme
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
    # Guards st.balloons() so a passing result celebrates once, not on every rerun.
    st.session_state.setdefault("celebrated", False)


def _reset_quiz() -> None:
    """Clear any in-flight quiz so a retake starts a fresh session."""
    st.session_state.session_id = None
    st.session_state.questions = []
    st.session_state.answers = {}
    st.session_state.q_index = 0
    st.session_state.start_meta = {}
    st.session_state.results = None
    st.session_state.celebrated = False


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
def _render_topic_group(header: str, rows: list[dict], done: bool) -> None:
    """Render one grouped section of the progress checklist as tinted rows."""
    st.subheader(f"{header} ({len(rows)})")
    if not rows:
        st.caption("— none —")
        return
    for row in rows:
        ui_theme.render(ui_theme.progress_row(row["id"], row["name"], done))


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
    _render_topic_group("✅ Completed", completed, done=True)
    _render_topic_group("⬜ Not yet covered", not_covered, done=False)


# --------------------------------------------------------------------------- #
# HOME / START
# --------------------------------------------------------------------------- #
def _render_start() -> None:
    """HOME: hero block, compact stat chips, and the primary start button.

    The title text lives in the hero HTML (not an ``st.title``) so it can carry
    the gradient treatment; the one-line completion summary stays an ``st.caption``
    so it remains simple, unstyled, and easy to read at a glance.
    """
    ui_theme.render(
        '<div class="qz-hero">'
        '<div class="qz-hero__title">🧠 LangGraph Quiz Agent</div>'
        '<p class="qz-hero__sub">Quiz yourself on the LangGraph topics you\'ve '
        f"completed. Score below {PASS_THRESHOLD:.0%} and you'll get a targeted, "
        "personalized study plan.</p></div>"
    )

    config = None
    try:
        config = load_config()
    except Exception as exc:  # noqa: BLE001 — surface config problems, not traces
        st.error(ui_helpers.friendly_error(exc))
    else:
        st.caption(ui_helpers.progress_summary(config))

    try:
        history = _service().history()
    except Exception:  # noqa: BLE001 — a history read must not block starting a quiz
        history = []
    latest = ui_helpers.latest_score(history)

    # Compact stat chips: topics completed · last score · attempts. Each chip
    # carries its number as text, so the colour is reinforcement, not the meaning.
    chips: list[str] = []
    if config is not None:
        done, total = ui_helpers.completion_stats(config)
        chips.append(ui_theme.chip(f"✅ {done}/{total} topics completed", "primary"))
    if latest is not None:
        band = ui_helpers.accuracy_band(latest)
        chips.append(ui_theme.chip(f"Last score {latest:.0%}", band))
    chips.append(ui_theme.chip(f"{len(history)} attempts taken", "muted"))
    ui_theme.render('<div class="qz-card__chips">', *chips, "</div>")

    st.write("")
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

    # Restyled as a floating pill (mechanics unchanged from the pre-redesign
    # fragment): normal → amber under 2 min → danger under 30s. Warning styling
    # still keys off the existing ui_helpers.countdown_is_warning threshold.
    label = f"⏱ {ui_helpers.format_countdown(remaining)} remaining"
    if remaining <= 30:
        cls, tail = "qz-timer qz-timer--danger", " — hurry!"
    elif ui_helpers.countdown_is_warning(remaining):
        cls, tail = "qz-timer qz-timer--warn", " — hurry!"
    else:
        cls, tail = "qz-timer", ""
    ui_theme.render(f'<div class="{cls}">{label}{tail}</div>')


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
    answers = st.session_state.answers

    # Segmented progress: one small bar per question — filled when answered, the
    # current one highlighted. Pure custom HTML, so it never fights AppTest.
    dots = []
    for i in range(total):
        cls = "qz-seg__dot"
        if i == idx:
            cls += " qz-seg__dot--current"
        elif answers.get(i) is not None:
            cls += " qz-seg__dot--done"
        dots.append(f'<div class="{cls}"></div>')
    ui_theme.render('<div class="qz-seg">', *dots, "</div>")
    st.caption(f"{answered} of {total} answered")

    question = questions[idx]
    topic_id = question.get("topic_id", "")
    difficulty = question.get("difficulty", "")
    diff_kind = difficulty if difficulty in ("recall", "conceptual", "code_reading") else "muted"

    with st.container(border=True):
        # Header row: topic + difficulty chips (text-labelled) on the left, the
        # question counter chip on the right.
        ui_theme.render(
            '<div class="qz-card__head">'
            '<div class="qz-card__chips">',
            ui_theme.chip(f"📘 {topic_id}", "primary"),
            ui_theme.chip(difficulty or "—", diff_kind),
            "</div>",
            ui_theme.chip(f"Question {idx + 1} of {total}", "muted"),
            "</div>",
        )
        _render_question_body(question)

        options = question.get("options", [])
        current = answers.get(idx)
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
    """Render recommendations as cards in a responsive 2-up column layout.

    Videos get a thumbnail derived from the stored URL (graceful when it can't be
    resolved); articles show their source domain instead. Both link on the title
    and carry a gap-topic chip.
    """
    columns = st.columns(2)
    for i, rec in enumerate(recs):
        topic_id = rec.get("gap_topic_id", "")
        topic_name = names.get(topic_id, topic_id)
        title = rec.get("title", "Untitled")
        url = rec.get("url", "")
        why = rec.get("why", "")
        with columns[i % 2]:
            if rec.get("kind") == "video":
                html = ui_theme.video_card(
                    title, url, ui_helpers.youtube_thumbnail(url),
                    rec.get("channel", ""), topic_name, why,
                )
            else:
                html = ui_theme.article_card(
                    title, url, ui_helpers.domain(url), topic_name, why,
                )
            ui_theme.render(html)


def _render_results() -> None:
    """RESULTS: score, per-topic accuracy, wrong-answer review, and study plan."""
    results = st.session_state.results
    if not results:
        st.info("No results yet. Head to Home to take a quiz.")
        return

    score = results["score"]
    passed = results["passed"]
    recommendations = results.get("recommendations") or []

    # Headline: pass celebrates once (balloons guarded by session flag so reruns
    # don't re-fire); a fail with a study plan is reframed supportively.
    if passed:
        st.header("🎉 Passed!")
        if not st.session_state.celebrated:
            st.balloons()
            st.session_state.celebrated = True
    elif recommendations:
        st.header("📚 Your personalized study plan is ready")
    else:
        st.header("Keep going — let's close the gaps")

    # Score gauge (band-coloured) alongside a compact stats column.
    col_gauge, col_stats = st.columns([3, 2])
    with col_gauge:
        st.plotly_chart(ui_theme.score_gauge(score), use_container_width=True)
    with col_stats:
        total_q = len(st.session_state.get("questions") or [])
        n_wrong = len(results.get("wrong_questions") or [])
        pills = [ui_theme.stat_pill("Score", f"{score:.0%}")]
        if total_q:
            pills.append(ui_theme.stat_pill("Correct", f"{total_q - n_wrong}/{total_q}"))
        pills.append(ui_theme.stat_pill("Attempt", f"#{results.get('attempt_number', '?')}"))
        if results.get("timer_enabled"):
            duration = results.get("duration_seconds")
            limit = results.get("time_limit_minutes")
            if duration is not None:
                pills.append(ui_theme.stat_pill(
                    "Time taken",
                    f"{ui_helpers.format_countdown(duration)} / {limit} min",
                ))
        ui_theme.render(*pills)

    # Slim danger banner on a fail (kept, restyled to one supportive line).
    if not passed:
        st.error(
            f"Scored {score:.0%} — below the {PASS_THRESHOLD:.0%} pass mark. "
            "Your weak topics and a personalized study plan are below."
        )

    # Timer summary: auto-submit notice + a TIMED OUT chip when applicable.
    if results.get("timer_enabled") and results.get("timed_out"):
        st.warning(
            "⏰ **Time's up — your quiz was submitted automatically.** "
            "Unanswered questions were marked wrong."
        )
        ui_theme.render(ui_theme.chip("⏰ TIMED OUT", "danger"))

    enabled = st.session_state.start_meta.get("enabled_topics", [])
    names = {t["id"]: t.get("name", t["id"]) for t in enabled}
    gap_topics = results.get("gap_topics") or []

    st.subheader("Per-topic accuracy")
    rows = ui_helpers.per_topic_rows(results["per_topic_accuracy"], enabled, gap_topics)
    if rows:
        st.plotly_chart(ui_theme.per_topic_bars(rows), use_container_width=True)
    else:
        st.caption("No per-topic data for this attempt.")

    wrong = results.get("wrong_questions") or []
    with st.expander(f"Review wrong answers ({len(wrong)})"):
        if not wrong:
            st.write("No wrong answers — nice work!")
        for wq in wrong:
            ui_theme.render(ui_theme.wrong_card(
                wq["question"], wq["topic_id"], wq.get("your_answer"),
                wq["correct_answer"], wq.get("explanation", ""),
            ))

    if not passed:
        gap_summary = results.get("gap_summary") or ""
        if gap_summary:
            st.info(f"**What to focus on:** {gap_summary}")

        videos, articles = ui_helpers.split_recommendations(recommendations)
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

    ui_theme.render(ui_theme.history_table(ui_helpers.history_rows(attempts)))
    st.subheader("Score trend")
    st.plotly_chart(
        ui_theme.history_trend(ui_helpers.history_scores(attempts)),
        use_container_width=True,
    )


# --------------------------------------------------------------------------- #
# Entrypoint
# --------------------------------------------------------------------------- #
def main() -> None:
    """Configure the page, seed state, and dispatch to the active view."""
    st.set_page_config(page_title="LangGraph Quiz Agent", page_icon="🧠")
    # Inject the design-system stylesheet exactly ONCE per page run (never in a
    # loop or fragment) so there's no repeated-injection jank.
    ui_theme.inject_css()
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
