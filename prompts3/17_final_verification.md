ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/, app.py, docs/, tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Final multi-user verification. All offline (mock LLM + search clients;
DATABASE_URL points at a temp SQLite file per test).

1. tests/test_e2e_phase3.py:
   Scenario A — two-user isolation, end to end through QuizService:
   - Register alice and bob. Alice fails a quiz (55%, gaps on topic "b").
   - Bob starts his FIRST quiz: assert the generation call received NO gap bias.
   - Alice retakes: assert her generation call DID receive bias toward "b".
   - history(alice) has 2 rows, history(bob) has his only; no cross-leaks.

   Scenario B — auth flow through the UI (AppTest, external boundaries mocked):
   - Register -> login -> take failing quiz -> results show recommendations ->
     logout -> login as second user -> history is empty.

   Scenario C — rate limit through the UI: 6th start of the day shows the
   friendly warning; attempts table has at most 5 rows for that user that day.

   Scenario D — storage parity guard: run one full flow against
   sqlite:///tmpfile and assert the attempt payload round-trips exactly
   (dict equality on score/gaps/recommendations/wrong_questions). If a Postgres
   URL is provided via TEST_POSTGRES_URL env var run the same against it,
   otherwise skip with a clear reason (so CI without Postgres stays green).

   Scenario E — regression: every phase-1 and phase-2 test still passes; any
   that were modified in phase 3 must have a one-line justification comment.

2. Cross-check docs vs code: DEPLOYMENT.md secret names match secrets_util
   usage; ARCHITECTURE.md tables match src/db.py models; fix drift.

3. Update README.md top section: local quickstart (SQLite, zero config) vs
   cloud (link DEPLOYMENT.md), and the one-line pitch now mentions multi-user.

4. Print a final summary: total tests, features verified, launch commands,
   deployment pointer, known limitations (e.g. in-memory quiz sessions are lost
   on app restart mid-quiz; public app URL; free-tier cold starts).

FINISH: `uv run pytest -q` fully green.
