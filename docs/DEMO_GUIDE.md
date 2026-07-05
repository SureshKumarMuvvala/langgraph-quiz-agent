# Demo Guide — LangGraph Quiz Agent (5–7 minutes)

A beat-by-beat script for presenting to a mentor. It runs the **Streamlit UI**
(the most visual path) with the **CLI** used for the history trend at the end.
Each beat has a **Talking point** — the one technical sentence to say out loud.

---

## 0. Setup checklist (30 seconds, done before you present)

- [ ] `.env` has the keys you'll use: `ANTHROPIC_API_KEY` (or `OPENAI_API_KEY`),
      plus `YOUTUBE_API_KEY` and `TAVILY_API_KEY` for the recommendation flow.
- [ ] `uv sync` has run at least once (the `.venv` exists).
- [ ] `topics.yaml` has exactly **two** topics `completed: true` (`overview`,
      `graph_api`) — a small enabled set makes the gap analysis easy to read.
- [ ] Decide which provider to demo live: **anthropic** (`claude-sonnet-4-6`) is
      the default; mention you can flip to **openai** (`gpt-4o-mini`) with one
      change in the **⚙️ Settings** provider selectbox in the sidebar — no code
      change.
- [ ] Optional: clear `attempts/` so the history trend starts clean, OR keep one
      prior attempt so History has something to show immediately.
- [ ] Launch the UI:

  ```bash
  uv run streamlit run app.py
  ```

---

## Beat 1 — Open on Course progress, flip a topic flag live (45s)

Start on the **📚 Course progress** page (sidebar) — "here's where I track the
course." It shows the completion bar with a percentage and every topic grouped
into **✅ Completed** and **⬜ Not yet covered**. Now open `topics.yaml` in your
editor, flip one more topic to `completed: true` (e.g. `state_reducers`), save,
and reload the page: the bar ticks up and the topic jumps from the **Not yet
covered** group into **Completed**.

> **Talking point:** "The quiz only ever draws from topics I've flagged
> `completed: true` in `topics.yaml` — `enabled_topics` filters that list, so the
> agent never quizzes me on material I haven't covered. This page is read-only;
> the flags live in the file."

*(For the rest of the demo you can flip it back to two topics so the fail is
easy to steer.)*

---

## Beat 2 — Start the quiz (30s)

In the sidebar's **⚙️ Settings**, confirm the **LLM provider** selectbox (leave
it on **anthropic** — its caption reads `Claude Sonnet 4.6`). Go to **🏠 Home**:
it's a lean landing screen — a one-line `📚 2/18 topics completed — quiz will
cover: …` summary and your latest score if you've taken one. Click **Start
quiz**; a spinner reads "Generating 20 questions…", then the Quiz screen shows
question 1 of 20.

> **Talking point:** "Questions are generated fresh every run by Claude through
> `.with_structured_output(QuizSet)` — a Pydantic schema that forces exactly 20
> MCQs, each with 4 options and one correct index, so we never parse free text
> and never hardcode a question."

---

## Beat 3 — Answer, deliberately failing ~55% (90s)

Walk through the questions using Previous/Next. **Deliberately get roughly 45%
wrong** — concentrate the wrong answers in ONE topic (say `graph_api`) so the gap
analysis is crisp. Point out the per-question topic tag and that code-reading
questions render their snippet in a code block. Once all 20 are answered, the
**✅ Submit quiz** button appears; click it (spinner: "Grading and building your
study plan…").

> **Talking point:** "Answers accumulate in `st.session_state` and only submit as
> a batch — the browser never sees `correct_index` or the explanation, because
> `start_quiz` strips the answer key and keeps it server-side under the
> `session_id`."

---

## Beat 4 — Show the gap analysis (45s)

On **Results**: a Plotly **donut score gauge** (~55%, ring in the danger band
with a marker at the 70% pass line) beside stat pills (score, correct `9/20`,
attempt #). Note the reframing — instead of a blunt "FAILED", the headline reads
**"📚 Your personalized study plan is ready"**, with a slim supportive danger
banner below. The **horizontal per-topic accuracy bars** colour each topic by
band with dashed pass (70%) / gap (60%) reference lines, and the **"What to
focus on"** summary names the gaps. Expand **Review wrong answers** to show each
miss as a card — your answer struck through in red, the correct answer in green.

> **Talking point:** "Grading is pure Python, but the gap *diagnosis* is a
> second LLM call — `analyze_gaps` ranks every topic below the 60%
> `gap_topic_threshold` worst-first and asks Claude to describe, in plain
> English, what I actually misunderstand. That prose is what drives the searches."

---

## Beat 5 — Show the 3 videos + 3 articles (60s)

Scroll to **🎬 Recommended videos** and **📄 Recommended articles** — three cards
each. Read one card's **"why"** line aloud and point at its **"Targets gap:"**
tag.

> **Talking point:** "This is the parallel step: `search_youtube` and
> `search_articles` fan out at the same time, each writing only the
> `recommendations` key. That key has an `operator.add` reducer, so LangGraph
> concatenates both branches' picks instead of raising a concurrent-write error —
> six resources, all tagged to the exact gap they close."

---

## Beat 6 — Retake to show refreshed recommendations (60s)

Click **🔁 Retake quiz** → back to Home → **Start quiz** again. Note (out loud)
that this new quiz is biased toward the previous gap, and after failing again the
recommendations are **freshly regenerated** — not cached from last time.

> **Talking point:** "The retake carries zero special logic — `load_config`
> reads the previous attempt's `gap_topics` into `previous_gaps`, `generate_quiz`
> steers ~40% of the new questions at them (`retake_gap_bias`), and because the
> searches are pure functions of the *current* gaps, the recommendations refresh
> for free."

---

## Beat 6b — Timed quiz auto-submit (optional showstopper, 45s)

Open `topics.yaml`, find the `quiz.timer` block, and flip `minutes: 20` to
`minutes: 1` (keep `enabled: true`), save. Back in the UI click **🔁 Retake
quiz** → **Start quiz**: the quiz header now shows a live **⏱ 00:59 remaining**
pill counting down. Answer just a handful of questions and *wait* — under two
minutes the pill turns amber, and when it hits zero the quiz **auto-submits
itself** and jumps to Results with a **"⏰ Time's up — your quiz was submitted
automatically"** banner, a **TIMED OUT** badge, and your time-taken. The
unanswered questions are scored wrong, but the gap analysis and study plan still
appear.

> **Talking point:** "The timer is config-driven and enforced server-side —
> `start_quiz` stamps an authoritative deadline in the session and the UI only
> counts down from it, so a page refresh can't buy more time. The countdown is an
> `@st.fragment(run_every='1s')`, so only the clock re-renders each second — it
> never resets the radio button I'm on. At zero the UI calls `auto_submit`, which
> grades whatever I'd answered and marks the rest wrong."

*(Flip `minutes` back to 20 — or `enabled: false` for the untimed flow — after
the demo.)*

---

## Beat 7 — Show the history trend (30s)

Either click **📊 History** in the UI (table + score line chart), or drop to a
terminal for the CLI view:

```bash
uv run python main.py --history
```

It prints a table of attempts and a trend line like `55% -> 60% 📈`.

> **Talking point:** "Every attempt persists to `attempts/attempt_N.json`, and
> both the CLI `--history` and the web History screen read it through the *same*
> parser — the two views can never diverge."

---

## Q&A prep — likely mentor questions

**1. "What happens if both search nodes write `recommendations` at once?"**
They don't collide. `recommendations` is declared
`Annotated[list[dict], operator.add]` in `QuizState`, so LangGraph merges the two
branches' lists by concatenation in the fan-in super-step. Without the reducer,
two branches writing the same key in one step would raise a concurrent-update
error.

**2. "How do you stop the browser user from seeing the answers?"**
`start_quiz` stores the full state (with the answer key) server-side under a
uuid4 `session_id` and returns questions with `correct_index` and `explanation`
stripped (`_public_question`). The answer key is only revealed by
`submit_answers`, after grading. A devtools user inspecting the payload sees no
correct answers.

**3. "What changes to add Gemini (a third provider)?"**
Three small edits in `src/llm.py`: add `"gemini"` to `VALID_PROVIDERS`, an entry
in `_PROVIDER_MODELS` and `_PROVIDER_KEY_VARS`, and a `get_llm` branch
constructing the LangChain Gemini chat model. No node changes — nodes only call
`generate_structured` / `generate_text`, which are provider-agnostic.

**4. "Why LangGraph instead of a plain function pipeline?"**
The flow has a real conditional branch (pass → congratulate, fail → remediate)
and a real parallel step (two searches). LangGraph expresses both declaratively —
a one-line conditional edge and a two-edge fan-out with a reducer — and the
compiled graph is introspectable via `main.py --graph`, which is exactly the
diagram in `docs/ARCHITECTURE.md`.

**5. "Does the service duplicate the graph's logic?"**
No. `QuizService` calls the *same* node functions the graph calls; it only splits
one run into two request/response phases (`start_quiz`, `submit_answers`) because
a browser can't use the CLI's blocking `input()`. It reproduces the reducer by
concatenating the two search nodes' outputs by hand — same result, no duplicated
node logic.

**6. "How do tests run without API keys or network?"**
Every external call goes through exactly two seams — `src/llm.py`
(`generate_structured` / `generate_text`) and `src/search_clients.py`
(`youtube_search` / `article_search`) — plus the `input_fn` seam for the CLI.
Tests monkeypatch those, so the full suite (110 tests) runs offline. Try it:
`uv run pytest -q`.

**7. "What if someone fails but no topic is under the threshold?"**
They still get a study plan. A learner can score below the 70% `pass_threshold`
while every topic sits *at or above* the 60% `gap_topic_threshold` (e.g. two
topics both at exactly 60%). The strict below-threshold rule alone would return
an empty gap list — bare "Recommended videos/articles" headers over nothing. So
on a failed attempt `analyze_gaps` guarantees a non-empty result: it tops the
strict set up to `min(2, enabled topics)` with the lowest-accuracy **relative
weak spots** (topics still below the pass bar but not under the gap line, so an
*aced* topic is never padded in), and frames `gap_summary` as "relative weak
spots" so the searches read as reinforcement. And if a search backend itself
raises, the node records a `search_errors` entry and the UI/CLI shows a visible
reason ("YouTube search failed: … — check YOUTUBE_API_KEY") instead of an empty
section.

**8. (bonus) "What's the YouTube quota cost?"**
A `search.list` call costs 100 units and the free tier is 10,000 units/day
(~100 searches). The flow caps at the 3 worst gaps with 1–2 queries each, so a
failing attempt uses ~6 searches (~600 units) — roughly 16 failing attempts/day
before the quota bites.
