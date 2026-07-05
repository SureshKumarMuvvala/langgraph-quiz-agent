ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: End-to-end verification of the whole product, fully offline.

1. tests/test_e2e.py — one test per scenario, invoking the COMPILED GRAPH end to end
   with: mocked src.llm functions (return a deterministic 20-question QuizSet over
   2 enabled topics + canned gap summaries/rankings), mocked search_clients functions
   (canned video/article results), scripted quiz answers via the injectable input
   function, tmp_path for topics.yaml and attempts/.

   Scenario A — FAIL path (score ~55%):
   - scripted answers produce 11/20 with topic "b" much weaker than topic "a".
   - Assert: passed is False; gap_topics contains "b" ranked first; exactly 3 video
     + 3 article recommendations, every gap_topic_id valid; attempt_1.json exists
     and its contents match the run.

   Scenario B — PASS path (score 85%):
   - Assert: passed is True; recommendations list is EMPTY (search nodes never ran —
     also assert the mocked search functions were not called); attempt file written.

   Scenario C — RETAKE loop:
   - Run Scenario A first, then a second graph invocation in the same tmp dirs.
   - Assert: attempt_number is 2; previous_gaps were loaded from attempt_1.json;
     the (mocked) generate call received an allocation plan biased toward the old
     gaps; attempt_2.json written with the NEW gaps and NEW recommendations.

2. Fix any real bugs these tests expose. Do not weaken the tests to pass.

3. Write README.md: what it is, setup (uv sync, cp .env.example .env, fill 3 keys,
   where to get a YouTube Data API v3 key and a Tavily key), how to flip topics.yaml
   flags, how to run (main.py / --history / --graph), and the mermaid diagram of the
   graph pasted in a code block.

FINISH: `uv run pytest -q` fully green. Print a short final summary of what was
verified and any known limitations.
