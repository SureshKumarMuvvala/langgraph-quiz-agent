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
