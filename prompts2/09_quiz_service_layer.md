ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Decouple the quiz flow from the terminal so a web UI can drive it. The CLI's
administer_test node uses blocking input(), which a web UI cannot use. Introduce a
service layer that splits one graph run into two UI-friendly phases, while keeping
the existing CLI and the existing LangGraph graph fully working.

1. src/service.py — class QuizService:
   - `start_quiz(provider: str | None = None) -> dict`
     Sets the provider if given, then runs load_config + generate_quiz (call the
     node functions directly, threading state between them). Returns
     {"session_id", "attempt_number", "questions": [... WITHOUT correct_index or
     explanation ...], "enabled_topics", "previous_gaps"}.
     Store the full state (including answers key) in an in-memory dict keyed by a
     uuid4 session_id.
   - `submit_answers(session_id: str, answers: list[int]) -> dict`
     Validates length/range, injects answers into the stored state, then runs
     grade -> (analyze_gaps -> search_youtube + search_articles if failed) ->
     save_attempt, reusing the SAME node functions the graph uses (no duplicated
     logic). Returns the complete result: score, passed, per_topic_accuracy,
     gap_topics, gap_summary, wrong_questions (now WITH correct answer text and
     explanation), recommendations, attempt_number.
   - `history() -> list[dict]` — parsed attempts/ files, oldest first.
   - Node print() calls must not pollute the service path: give grade/present
     nodes a quiet mode (e.g. a verbose flag or move printing into the CLI layer)
     — choose the cleanest refactor that keeps CLI output identical.

2. Keep the LangGraph graph (src/graph.py) and `python main.py` CLI flow working
   exactly as before — the graph remains the canonical architecture (and the demo
   diagram); the service is a thin orchestration facade over the same nodes for
   request/response UIs. Add a comment block in service.py explaining this
   relationship in 3-4 sentences.

3. Security detail: questions returned by start_quiz MUST NOT contain
   correct_index or explanation (a browser user could open devtools and cheat).
   Add a test asserting those keys are absent.

4. tests/test_service.py (offline; mock src.llm and src.search_clients as in
   phase-1 tests):
   - start_quiz returns 20 questions stripped of answers.
   - submit with wrong-length answer list raises ValueError.
   - failing submission (55%) returns 3 videos + 3 articles and writes attempt_N.json.
   - passing submission returns empty recommendations and search mocks not called.
   - two sequential sessions produce attempt numbers N and N+1.
   - unknown session_id raises KeyError.

5. Update CLAUDE.md: append "## Service layer" section — UI code may ONLY talk to
   QuizService, never to nodes or the graph directly.

FINISH: `uv run pytest -q` fully green, and `uv run python main.py --graph` still works.
