# UI Sitemap — Streamlit app (`app.py`)

The web UI is a thin rendering shell over `QuizService`. It has **four screens**
driven by a single `st.session_state["view"]` string (`"start"`, `"quiz"`,
`"results"`, `"history"`), dispatched by `main()`. A persistent sidebar
(`_render_sidebar`) offers **🏠 Home** (resets any in-flight quiz → `start`) and
**📊 History** (→ `history`) from every screen. All logic that isn't Streamlit
rendering lives in `src/ui_helpers.py`; every backend call goes through one
`QuizService` held in `st.session_state.service`.

```mermaid
flowchart TD
    Home["Home / Start (view = start)"]
    Quiz["Quiz (view = quiz)"]
    Results["Results (view = results)"]
    History["History (view = history)"]

    Home -->|"Start quiz -> start_quiz()"| Quiz
    Quiz -->|"Previous / Next (loop over 20 questions)"| Quiz
    Quiz -->|"Submit quiz -> submit_answers()"| Results
    Results -->|"Retake quiz (reset + Home)"| Home
    Results -->|"View history"| History
    History -->|"Sidebar: Home (reset)"| Home
    Home -->|"Sidebar: History"| History
    Quiz -->|"Sidebar: Home (reset) / History"| Home
    Results -->|"Sidebar: Home / History"| History
```

## Shared session_state keys (`_init_state`)

Seeded once per browser session:

| Key | Default | Meaning |
|---|---|---|
| `view` | `"start"` | Which screen is active. |
| `provider` | `"anthropic"` | Selected LLM provider. |
| `session_id` | `None` | Server-side quiz id from `start_quiz`. |
| `questions` | `[]` | Answer-stripped questions for the current quiz. |
| `answers` | `{}` | `q_index -> chosen option index`. |
| `q_index` | `0` | Which question is on screen. |
| `start_meta` | `{}` | `attempt_number`, `enabled_topics`, `previous_gaps`. |
| `results` | `None` | Full result payload from `submit_answers`. |
| `service` | (lazy) | The per-session `QuizService` (`_service()`). |

`_reset_quiz()` clears `session_id`, `questions`, `answers`, `q_index`,
`start_meta`, and `results` — used on Home and Retake so a new quiz starts fresh.

---

## Screen 1 — Home / Start (`_render_start`)

**Purpose:** show read-only course progress from `topics.yaml`, let the learner
pick a provider, and start a new 20-question quiz.

**Visible elements:**
- **Title + caption** — `🧠 LangGraph Quiz Agent`; caption names the
  `PASS_THRESHOLD` (rendered as `70%`).
- **Course progress panel** (`_render_progress_panel`):
  - `st.progress` bar showing `done of total topics completed`
    (`ui_helpers.completion_stats`).
  - One row per topic (`ui_helpers.topic_rows`): `✅`/`⬜` + `**id** — name`.
- **Provider selector** — `st.radio` over `("anthropic", "openai")`, horizontal,
  with captions from `ui_helpers.PROVIDER_CAPTIONS`
  (`Claude Sonnet 4.6` / `GPT-4o mini`).
- **Start quiz button** (`type="primary"`) — shows a
  `st.spinner("Generating 20 questions...")` while it runs.

**Backend call:** `_service().start_quiz(provider)` → returns
`session_id`, `attempt_number`, `questions` (answer key stripped),
`enabled_topics`, `previous_gaps`.

**State reads:** `provider`. **State writes on start:** `session_id`,
`questions`, `answers = {}`, `q_index = 0`, `start_meta`, `view = "quiz"`, then
`st.rerun()`. The radio also writes `provider` on every render.

**Error states:** progress panel wraps `load_config()` and the start button
wraps `start_quiz()`; any exception renders via `st.error(friendly_error(exc))` —
e.g. a missing key surfaces as
`Missing API key for LLM provider 'anthropic': set ANTHROPIC_API_KEY ...`,
never a stack trace.

---

## Screen 2 — Quiz (`_render_quiz`)

**Purpose:** present one question at a time, accumulate answers, and allow
submission once all 20 are answered.

**Visible elements:**
- **Progress bar** — `answered / total`, captioned
  `Question {idx+1} of {total} · {answered} answered`
  (`ui_helpers.answered_count`).
- **Topic caption** — `` Topic: `topic_id`  ·  difficulty ``.
- **Question body** (`_render_question_body`) — `ui_helpers.split_code_segments`
  splits the text so fenced ```` ``` ```` code blocks render via `st.code` and
  prose via `st.markdown`.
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
`ui_helpers.answers_to_list(answers, total)` then
`_service().submit_answers(session_id, answers)`, under a
`st.spinner("Grading and building your study plan...")`.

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
- **Title** `Your results`.
- **Score metric** — `st.metric("Score", "{score:.0%}")`.
- **Pass/fail banner** — `st.success("🎉 PASSED — above the 70% threshold!")`
  or `st.error("📉 FAILED — below the 70% threshold.")` at `PASS_THRESHOLD`.
- **Per-topic accuracy** (`ui_helpers.per_topic_rows`) — a `st.bar_chart` of
  `name -> accuracy`, then one `st.progress` per topic with a `⚠️ gap` flag on
  gap topics.
- **Wrong-answer review** — an expander `Review wrong answers (N)`; each item
  shows the question, topic, your answer (or `_(unanswered)_`), the **correct
  answer**, and the explanation caption.
- **On a fail only:**
  - `st.info("**What to focus on:** {gap_summary}")`.
  - **🎬 Recommended videos** and **📄 Recommended articles** — bordered cards
    (`_render_rec_cards`) from `ui_helpers.split_recommendations`; each card shows
    a linked title, optional `📺 channel`, the `why` text, and
    `Targets gap: {topic_name}`.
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
- **Attempts table** (`st.dataframe`, `ui_helpers.history_rows`) — columns
  `Attempt`, `Date` (first 19 chars of the timestamp), `Score` (`{:.0%}`),
  `Result` (`PASS`/`FAIL`), `Gap topics` (comma-joined or `—`).
- **Score trend** — `st.line_chart(ui_helpers.history_scores(attempts))`.
- Empty guard: `No attempts yet — take a quiz from the Home screen.`

**Backend call:** `_service().history()` → parsed `attempts/attempt_N.json`
records, oldest first (same parser as the `--history` CLI).

**State reads:** none beyond the service. **State writes:** none (navigation via
sidebar only).

**Error states:** `history()` wrapped in `st.error(friendly_error(exc))`.

---

## Rebuild checklist

To reconstruct the UI from this document: seed the `_init_state` keys; render the
sidebar with Home/History; dispatch on `view`; for each screen, wire the listed
`QuizService` call, read/write the listed session_state keys, and wrap every
backend call in `try/except` → `st.error(ui_helpers.friendly_error(exc))`. Keep
all non-render logic in `src/ui_helpers.py`; never call a node or the graph from
`app.py`.
