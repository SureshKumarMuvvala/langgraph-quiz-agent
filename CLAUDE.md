# Project: LangGraph Quiz Agent

Purpose: CLI agent that quizzes me (20 MCQs) on LangGraph topics I've completed
(flagged in topics.yaml). If score < 70%, it identifies my per-topic knowledge
gaps, then finds 3 YouTube videos + 3 articles targeting those exact gaps.
Every retake regenerates the quiz (biased toward previous gaps) and refreshes
recommendations based on the new gaps.

## Stack
- Python 3.11+, `uv` for dependency management (`uv init`, `uv add`, `uv run`)
- langgraph, langchain, langchain-anthropic (Claude for question generation & ranking)
- google-api-python-client (YouTube Data API v3)
- tavily-python (article search)
- pyyaml, python-dotenv, pydantic, pytest

## Architecture (non-negotiable)
Build as a LangGraph StateGraph:

load_config -> generate_quiz -> administer_test -> grade
  grade --(score >= pass_threshold)--> congratulate -> save_attempt -> END
  grade --(score <  pass_threshold)--> analyze_gaps -> [search_youtube || search_articles] (parallel)
                                        -> present_recommendations -> save_attempt -> END

- State: `QuizState` TypedDict in src/state.py (already specified in prompts).
- `recommendations` key uses an `Annotated[list, operator.add]` reducer so the two
  parallel search nodes merge cleanly.
- One node = one function in src/nodes/. Keep nodes pure; isolate side effects
  (file I/O, input()) so they can be mocked in tests.

## Rules
- Questions are generated fresh every run via Claude with STRUCTURED OUTPUT
  (Pydantic models via `.with_structured_output()`). Never parse free text.
  Never hardcode questions.
- Every question is tagged with a topic_id from topics.yaml, has exactly 4
  options, exactly one correct answer, and a one-line explanation.
- Quiz content must stay strictly within the scope of
  https://docs.langchain.com/oss/python/langgraph/* — no LangChain-only or
  LangSmith-only trivia unless the topic is enabled in topics.yaml.
- Attempts persist to attempts/attempt_N.json (timestamp, score, per-topic
  breakdown, wrong questions, recommendations given).
- API keys come from .env: ANTHROPIC_API_KEY, YOUTUBE_API_KEY, TAVILY_API_KEY.
  Load with python-dotenv. NEVER commit .env; keep .env.example updated instead.
- Model for generation/ranking: claude-sonnet-4-6 (alias "sonnet" is fine).

## Testing discipline (critical — headless build depends on this)
- Every feature ships with pytest tests in tests/.
- All LLM calls and external APIs (YouTube, Tavily) must be mockable via a thin
  wrapper layer, so tests never hit the network and never need API keys.
- Before finishing ANY task: run `uv run pytest -q` and make it pass.
- Do not delete or weaken existing tests to make new code pass.

## Conventions
- src/ layout: src/state.py, src/models.py, src/config.py, src/nodes/*.py,
  src/graph.py, main.py at repo root.
- Type hints everywhere. Docstring on every node explaining its state reads/writes.
- CLI output should be clean and readable (plain print is fine; rich is optional).

## LLM providers
The LLM provider is selectable between two backends:
- **anthropic** — ChatAnthropic, model `claude-sonnet-4-6`
- **openai** — ChatOpenAI, model `gpt-4o-mini`

Both run at temperature 0.7 and both go through `.with_structured_output()` in
`generate_structured` (LangChain normalizes each provider's tool-calling into the
same interface). Only the SELECTED provider's API key is required
(`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`); a missing key raises RuntimeError
naming the exact var.

Provider is resolved by `src.llm.resolve_provider()`, precedence highest-first:
1. explicit argument / runtime override via `set_provider()` (used by the
   `--provider {anthropic,openai}` CLI flag)
2. the `LLM_PROVIDER` environment variable
3. the `llm.provider` key in topics.yaml (default `anthropic`)
4. the `anthropic` fallback

Rule: nodes must NEVER import `ChatAnthropic`/`ChatOpenAI` directly — only
`src/llm.py` may. Nodes talk to the model solely through `generate_structured`,
`generate_text`, and `get_llm`.

## Service layer
`src/service.py` (`QuizService`) is a thin facade over the SAME node functions
for request/response UIs (e.g. a web front-end) that cannot use the CLI's
blocking `input()`. It splits one graph run into two phases:
- `start_quiz(provider=None) -> dict` — runs load_config + generate_quiz, stores
  the full state (with the answer key) under an in-memory uuid4 `session_id`, and
  returns the questions with `correct_index`/`explanation` STRIPPED (a browser
  user must not be able to read the answers from the payload).
- `submit_answers(session_id, answers) -> dict` — validates the answers, then
  runs grade -> (analyze_gaps + search_youtube + search_articles if failed) ->
  save_attempt and returns the full result (now with correct answers +
  explanations).
- `history() -> list[dict]` — parsed attempt files, oldest first.

The LangGraph graph (`src/graph.py`) remains the canonical architecture; the
service never duplicates node logic. Printing nodes take a `verbose` flag
(default True → CLI/graph output unchanged) that the service sets False.

Rule: UI code may talk ONLY to `QuizService` — never to the nodes or the graph
directly.

## UI
A Streamlit web app lives at `app.py` (repo root); run it with
`uv run streamlit run app.py`. It is a thin rendering shell that talks ONLY to
`QuizService` — never to the nodes or the graph directly. All non-trivial,
Streamlit-free logic (completion counting, question code-block splitting,
recommendation grouping, per-topic rows, history shaping, friendly errors) lives
in `src/ui_helpers.py` so it stays unit-testable.

Navigation: a persistent sidebar carries **Home**, **Course progress**, and
**History** nav plus a global **⚙️ Settings** section holding the LLM provider
selector (persisted in `st.session_state["provider"]`, defaulted via
`src.llm.resolve_provider()`, passed to `start_quiz` on the NEXT quiz only —
changing it mid-quiz never touches the in-flight session).

Five screens driven by `st.session_state["view"]`: HOME/START (lean: title, a
one-line completion summary, latest score, start button), COURSE PROGRESS
(read-only course map from topics.yaml — completion bar with percentage plus
topics grouped into Completed / Not yet covered; flags are flipped in the file),
QUIZ (one question at a time, answers accumulate, submit only when all 20 are
answered), RESULTS (score metric, pass/fail banner at the 70% threshold,
per-topic accuracy chart, wrong-answer review, and — on a fail — 3 video +
3 article recommendation cards), and HISTORY (attempt table + score trend). A
missing API key surfaces as a friendly `st.error` (or a compact sidebar warning
caption), not a stack trace.

Tests: `tests/test_ui_helpers.py` unit-tests the pure helpers;
`tests/test_ui.py` uses `streamlit.testing.v1.AppTest` with `QuizService`
patched (via `src.service.QuizService`) to smoke the home/quiz/results/history
flows without network or API keys.
