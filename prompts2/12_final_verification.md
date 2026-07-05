ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/, app.py, docs/, tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Final verification pass for phase 2. All offline (mock LLM + search clients).

1. tests/test_e2e_phase2.py:
   Scenario A — provider parity: run the full service flow (start_quiz +
   failing submit_answers) once with provider forced to "anthropic" and once to
   "openai" (patch get_llm / provider classes; no network). Assert identical
   result STRUCTURE both times (same keys, 20 questions, 3 videos, 3 articles)
   and that the correct provider class was requested each time.

   Scenario B — UI-to-service integration: with AppTest and only the EXTERNAL
   boundaries mocked (src.llm, src.search_clients — real QuizService), drive:
   start -> answer all 20 (scripted to ~55%) -> submit -> assert the results view
   contains the score, FAILED banner, and 6 recommendation links; assert
   attempt file written to a tmp attempts dir.

   Scenario C — provider misconfiguration: selected provider's key missing ->
   service raises the friendly RuntimeError; AppTest shows st.error containing
   the env var name; no attempt file written.

   Scenario D — regression: the ORIGINAL CLI graph path (phase-1 e2e tests) still
   passes untouched. If any phase-1 test was modified during phase 2, justify each
   modification in a comment or revert it.

2. Run the whole suite; fix real bugs; never weaken tests to pass.

3. Cross-check docs vs code: node names in docs/ARCHITECTURE.md match
   src/graph.py; screens in docs/SITEMAP.md match app.py sections; fix any drift.

4. Print a final summary: test counts, features verified, how to launch
   (CLI + UI), and any known limitations.

FINISH: `uv run pytest -q` fully green.
