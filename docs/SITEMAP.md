# UI Sitemap — Streamlit app (`app.py`)

The web UI is a thin rendering shell over `QuizService`. It has **five screens**
driven by a single `st.session_state["view"]` string (`"start"`, `"progress"`,
`"quiz"`, `"results"`, `"history"`), dispatched by `main()`. A persistent sidebar
(`_render_sidebar`) offers **🏠 Home** (resets any in-flight quiz → `start`),
**📚 Course progress** (→ `progress`), and **📊 History** (→ `history`) from
every screen, plus a global **⚙️ Settings** section (`_render_settings`) holding
the LLM-provider selector. All logic that isn't Streamlit rendering lives in
`src/ui_helpers.py`; every backend call goes through one `QuizService` held in
`st.session_state.service`.

**Design system.** Visual tokens live in two files only: `.streamlit/config.toml`
`[theme]` (Streamlit's own chrome) and `src/ui_theme.py` — the `COLORS` dict
mirroring those hex values, the HTML renderers (`chip`, `card`, `stat_pill`,
`video_card`, `article_card`, `wrong_card`, `progress_row`, `history_table`), and
the Plotly figure builders (`score_gauge`, `per_topic_bars`, `history_trend`).
ALL custom CSS is a single `<style>` block emitted once per run by
`ui_theme.inject_css()` (called from `main()`, never in a loop/fragment).
`ui_theme` is pure presentation — no business logic; banding *decisions* come
from `ui_helpers.accuracy_band` and only the *paint* (`COLORS[band]`) happens
here.

```mermaid
flowchart TD
    Home["Home / Start (view = start)"]
    Progress["Course progress (view = progress)"]
    Quiz["Quiz (view = quiz)"]
    Results["Results (view = results)"]
    History["History (view = history)"]

    Home -->|"Start quiz -> start_quiz()"| Quiz
    Quiz -->|"Previous / Next (loop over 20 questions)"| Quiz
    Quiz -->|"Submit quiz -> submit_answers()"| Results
    Results -->|"Retake quiz (reset + Home)"| Home
    Results -->|"View history"| History

    subgraph Sidebar["Sidebar (global) — nav + ⚙️ Settings provider selector"]
        direction LR
        navHome["🏠 Home (reset)"]
        navProgress["📚 Course progress"]
        navHistory["📊 History"]
    end

    Sidebar -.->|"🏠 Home (reset)"| Home
    Sidebar -.->|"📚 Course progress"| Progress
    Sidebar -.->|"📊 History"| History
```

## Shared session_state keys (`_init_state`)

Seeded once per browser session:

| Key | Default | Meaning |
|---|---|---|
| `view` | `"start"` | Which screen is active (`start`/`progress`/`quiz`/`results`/`history`). |
| `provider` | resolved (`_default_provider` → `llm.resolve_provider()`) | Selected LLM provider; set by the sidebar selectbox, read by `start_quiz`. |
| `provider_select` | (widget) | Backing key for the sidebar provider selectbox. |
| `session_id` | `None` | Server-side quiz id from `start_quiz`. |
| `questions` | `[]` | Answer-stripped questions for the current quiz. |
| `answers` | `{}` | `q_index -> chosen option index`. |
| `q_index` | `0` | Which question is on screen. |
| `start_meta` | `{}` | `attempt_number`, `enabled_topics`, `previous_gaps`, and `timer` (the server `timer` block — `deadline_utc_iso` etc. — or `None` when the backend timer is off). |
| `results` | `None` | Full result payload from `submit_answers`. |
| `service` | (lazy) | The per-session `QuizService` (`_service()`). |

`_reset_quiz()` clears `session_id`, `questions`, `answers`, `q_index`,
`start_meta`, and `results` — used on Home and Retake so a new quiz starts fresh.

---

## Sidebar (global) — nav + Settings (`_render_sidebar` / `_render_settings`)

Rendered on **every** screen, above the dispatched view.

**Navigation buttons:**
- **🏠 Home** — `_reset_quiz()` then `view = "start"`.
- **📚 Course progress** — `view = "progress"` (no reset; a quiz stays in flight).
- **📊 History** — `view = "history"`.

**⚙️ Settings** (`_render_settings`, below an `st.divider()`):
- **LLM provider selectbox** — `st.selectbox` over `("anthropic", "openai")`,
  `key="provider_select"`, its index seeded from `st.session_state.provider`;
  the choice is written back to `st.session_state.provider` so it persists across
  page switches.
- **Model caption** — `ui_helpers.PROVIDER_CAPTIONS[provider]`
  (`Claude Sonnet 4.6` / `GPT-4o mini`).
- **Missing-key warning** — if `llm.missing_key_message(provider)` is non-None, a
  compact `⚠️ …` caption reusing the same friendly text `get_llm` would raise
  (does not block navigation).
- **In-quiz notice** — while a quiz is in progress (`view == "quiz"` and a live
  `session_id`), a caption `Applies to your next quiz.` — changing the provider
  never disturbs the in-flight session, only the next `start_quiz`.

**Default provider:** `_default_provider()` defers to `llm.resolve_provider()`
(precedence: `LLM_PROVIDER` env → `llm.provider` in `topics.yaml` → `anthropic`),
falling back to `anthropic` if resolution raises. The UI never duplicates that
logic.

---

## Screen 1 — Home / Start (`_render_start`)

**Purpose:** a lean landing screen — a one-line progress summary, the latest
score if any, and a prominent Start button. (The full checklist moved to Course
progress; the provider selector moved to the sidebar.)

**Visible elements:**
- **Hero block** — a gradient `qz-hero` card (custom HTML via `ui_theme.render`)
  carrying the `🧠 LangGraph Quiz Agent` title and a one-liner naming the
  `PASS_THRESHOLD` (rendered as `70%`).
- **Compact progress summary** — a single caption from
  `ui_helpers.progress_summary(config)`, e.g.
  `📚 2/18 topics completed — quiz will cover: overview, graph_api` (enabled
  topic ids only).
- **Stat chips** — a `qz-card__chips` row of `ui_theme.chip`s: topics completed
  (`✅ N/total`), last score (`ui_helpers.latest_score`, coloured by
  `ui_helpers.accuracy_band`) when at least one attempt exists, and attempts
  taken. Each chip carries its number as text, so colour is reinforcement only.
- **Start quiz button** (`type="primary"`) — shows a
  `st.spinner("Generating 20 questions...")` while it runs.

**Backend call:** `_service().start_quiz(provider)` with
`provider = st.session_state.provider` (from the sidebar) → returns
`session_id`, `attempt_number`, `questions` (answer key stripped),
`enabled_topics`, `previous_gaps`. Also reads `_service().history()` for the
latest score.

**State reads:** `provider`. **State writes on start:** `session_id`,
`questions`, `answers = {}`, `q_index = 0`, `start_meta`, `view = "quiz"`, then
`st.rerun()`.

**Error states:** the summary wraps `load_config()` and the start button wraps
`start_quiz()`; any exception renders via `st.error(friendly_error(exc))` — e.g.
a missing key surfaces as
`Missing API key for LLM provider 'anthropic': set ANTHROPIC_API_KEY ...`,
never a stack trace. A failing `history()` read is swallowed (no metric shown)
so it can never block starting a quiz.

---

## Screen 1b — Course progress (`_render_progress`)

**Purpose:** the full read-only course map from `topics.yaml` — a completion bar
plus every topic grouped into Completed / Not yet covered.

**Visible elements:**
- **Title** `📚 Course progress` and a caption explaining flags are flipped
  `completed: true` in `topics.yaml` as the course progresses (read-only here).
- **Completion bar** — `st.progress` showing
  `done of total topics completed (pct%)` (`ui_helpers.completion_stats` +
  `ui_helpers.completion_percent`).
- **Grouped checklist** (`ui_helpers.topic_groups`, `_render_topic_group`):
  - **✅ Completed (N)** — one `✅ **id** — name` row per completed topic.
  - **⬜ Not yet covered (N)** — one `⬜ **id** — name` row per remaining topic.
  - Each group preserves `topics.yaml` order; an empty group shows `— none —`.

**Backend call:** `load_config()` only (no service call).

**State reads:** none. **State writes:** none (read-only; navigation is via the
sidebar).

**Error states:** `load_config()` wrapped in `st.error(friendly_error(exc))`.

---

## Screen 2 — Quiz (`_render_quiz`)

**Purpose:** present one question at a time, accumulate answers, and allow
submission once all 20 are answered.

**Visible elements:**
- **Live countdown** (only when the backend timer is enabled) — a
  `⏱ MM:SS remaining` pill rendered by `_render_countdown`, an
  `@st.fragment(run_every="1s")` that reruns ONLY the clock (never the quiz form,
  so the current radio selection is preserved). Remaining time is recomputed each
  tick from the SERVER `deadline_utc_iso` (`ui_helpers.seconds_remaining`), so a
  refresh can't extend it; it flips to warning styling under 2 minutes
  (`ui_helpers.countdown_is_warning`) and to danger under 30s. At zero it calls
  `_auto_submit_quiz()` → `_service().auto_submit(...)` and routes to Results.
- **Segmented progress** — a `qz-seg` row of one small dot per question (filled
  `--done` when answered, `--current` highlighted for the active one; pure custom
  HTML so it never fights AppTest), plus a `{answered} of {total} answered`
  caption (`ui_helpers.answered_count`).
- **Question card** (`st.container(border=True)`) with a header row: a topic chip
  (`📘 topic_id`) and a difficulty chip (`recall`/`conceptual`/`code_reading`,
  each a distinct muted colour) on the left, a `Question {idx+1} of {total}`
  counter chip on the right — all `ui_theme.chip`s, meaning carried by text.
- **Question body** (`_render_question_body`) — `ui_helpers.split_code_segments`
  splits the text so fenced ```` ``` ```` code blocks render via `st.code`
  (unstyled) and prose via `st.markdown`.
- **Answer radio** — options rendered by index, `format_func` shows the option
  text; pre-selected from `answers[idx]` if already chosen.
- **Previous / Next buttons** — two columns; `Previous` disabled on the first
  question, `Next` disabled on the last.
- **Submit region** (`st.divider` above):
  - If all answered (`ui_helpers.all_answered`): **✅ Submit quiz** (primary).
  - Else: a `st.warning` naming the unanswered count, plus an expander
    **"Submit anyway (unanswered count as wrong)"** with a submit button.
- Empty-quiz guard: if `questions` is empty, shows
  `No quiz in progress. Head to Home to start one.`

**Backend call:** `_submit_quiz()` →
`ui_helpers.answers_to_option_list(answers, total)` (unanswered slots stay
`None` → counted wrong) then `_service().submit_answers(session_id, answers)`,
under a `st.spinner("Grading and building your study plan...")`.

**State reads:** `questions`, `answers`, `q_index`, `session_id`.
**State writes:** `answers[idx]` on each selection; `q_index` on Previous/Next;
on submit → `results`, `view = "results"`, `st.rerun()`.

**Error states:** `submit_answers` is wrapped in
`st.error(friendly_error(exc))` (e.g. an unknown `session_id` → `KeyError`, or a
malformed answers list → `ValueError`). The "unanswered" warning is the primary
gate against an incomplete submission.

---

## Screen 3 — Results (`_render_results`)

**Purpose:** show the score, per-topic accuracy, a wrong-answer review, and — on
a fail — the targeted study plan (3 videos + 3 articles).

**Visible elements:**
- **Headline** (`st.header`) — reframed by outcome: `🎉 Passed!` on a pass (plus
  a one-shot `st.balloons()` guarded by `st.session_state.celebrated` so reruns
  don't re-fire); `📚 Your personalized study plan is ready` on a fail that has
  recommendations; `Keep going — let's close the gaps` on a fail with none.
- **Score gauge + stats** — two columns. Left: a Plotly donut gauge
  (`ui_theme.score_gauge`) with the score % in the centre, the ring coloured by
  `ui_helpers.accuracy_band` (danger <60 / warning 60-69 / success ≥70) and a
  marker at the 70% pass line. Right: a column of `ui_theme.stat_pill`s — Score,
  Correct (`{n}/{total}`), Attempt (`#N`), and (timed quizzes) Time taken
  (`MM:SS / N min`).
- **Slim danger banner** (fail only) — one supportive `st.error` line naming the
  score vs the 70% pass mark; the blunt "FAILED" is gone.
- **Timer summary** (only when `results["timer_enabled"]` and `timed_out`) — an
  `st.warning` (*"⏰ Time's up — your quiz was submitted automatically…"*) plus a
  styled `⏰ TIMED OUT` chip (`ui_theme.chip(..., "danger")`).
- **Per-topic accuracy** (`ui_helpers.per_topic_rows`) — horizontal Plotly bars
  (`ui_theme.per_topic_bars`), one row per topic, each bar band-coloured with a
  `%` label, dashed vertical pass line at 70% and a subtle dotted gap line at
  60%; long topic names truncated on the tick with the full name in hover.
- **Wrong-answer review** — an expander `Review wrong answers (N)`; each item is a
  bordered `ui_theme.wrong_card` — question, topic chip, your answer struck
  through in danger colour (or `(unanswered)`), the correct answer in success
  colour, and the explanation in a muted callout.
- **On a fail only:**
  - `st.info("**What to focus on:** {gap_summary}")`.
  - **🎬 Recommended videos** and **📄 Recommended articles** — cards in a
    responsive 2-up column layout (`_render_rec_cards`) from
    `ui_helpers.split_recommendations`. Video cards (`ui_theme.video_card`) show a
    YouTube thumbnail on the left (`ui_helpers.youtube_thumbnail` derives the id;
    a missing/broken image degrades gracefully to a text-only card), a linked
    title, optional `📺 channel`, a gap-topic chip, and the italic `why` line.
    Article cards (`ui_theme.article_card`) drop the thumbnail and show the source
    domain (`ui_helpers.domain`) instead. Empty groups show a
    `ui_helpers.recommendation_notice` (never a bare header).
- **Retake quiz** and **View history** buttons (two columns).

**Backend call:** none directly — it renders the `results` dict produced by
`submit_answers`. Retake calls `_reset_quiz()`; the recommendation/topic data
already lives in `results` and `start_meta`.

**State reads:** `results`, `start_meta` (`enabled_topics` for topic names).
**State writes:** Retake → `_reset_quiz()` + `view = "start"`; View history →
`view = "history"`. Guard: if `results` is falsy, shows
`No results yet. Head to Home to take a quiz.`

**Error states:** none of its own (it renders already-computed data); errors were
surfaced upstream on submit.

---

## Screen 4 — History (`_render_history`)

**Purpose:** show every past attempt as a table plus a score-over-time trend.

**Visible elements:**
- **Title** `📊 Attempt history`.
- **Attempts table** (`ui_theme.history_table` over `ui_helpers.history_rows`) —
  a custom HTML `qz-table` with columns `Attempt`, `Date` (first 19 chars of the
  timestamp), `Score` (`{:.0%}`), `Result` (a PASS/FAIL chip — success/danger,
  text inside so colour never stands alone), `Gap topics` (comma-joined or `—`).
- **Score trend** — a Plotly line (`ui_theme.history_trend` over
  `ui_helpers.history_scores`) with markers and a dashed 70% pass reference line.
- Empty guard: `No attempts yet — take a quiz from the Home screen.`

**Backend call:** `_service().history()` → parsed `attempts/attempt_N.json`
records, oldest first (same parser as the `--history` CLI).

**State reads:** none beyond the service. **State writes:** none (navigation via
sidebar only).

**Error states:** `history()` wrapped in `st.error(friendly_error(exc))`.

---

## Rebuild checklist

To reconstruct the UI from this document: seed the `_init_state` keys; render the
sidebar with Home/Course progress/History nav plus the ⚙️ Settings provider
selector; dispatch on `view`; for each screen, wire the listed
`QuizService` call, read/write the listed session_state keys, and wrap every
backend call in `try/except` → `st.error(ui_helpers.friendly_error(exc))`. Inject
`ui_theme.inject_css()` once at the top of `main()`, and compose the custom HTML
via the `ui_theme` renderers (chips, cards, pills) and Plotly builders. Keep all
non-render logic in `src/ui_helpers.py` and all styling in `src/ui_theme.py` /
`.streamlit/config.toml`; never call a node or the graph from `app.py`.
