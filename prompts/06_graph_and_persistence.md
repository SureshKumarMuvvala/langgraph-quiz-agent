ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Wire the full LangGraph StateGraph, add attempt persistence, and finish main.py.

1. src/nodes/save_attempt.py — `save_attempt_node(state) -> dict`:
   - Write attempts/attempt_{N}.json containing: attempt_number, ISO timestamp,
     score, passed, per_topic_accuracy, gap_topics, gap_summary,
     wrong_questions (question text, user's answer text, correct answer text, topic_id),
     recommendations. Pretty-printed JSON, UTF-8.

2. src/graph.py — `build_graph()`:
   - StateGraph(QuizState) with nodes: load_config, generate_quiz, administer_test,
     grade, congratulate, analyze_gaps, search_youtube, search_articles,
     present_recommendations, save_attempt.
   - Edges: START -> load_config -> generate_quiz -> administer_test -> grade.
   - add_conditional_edges on grade using state["passed"]:
       True  -> congratulate
       False -> analyze_gaps
   - analyze_gaps -> search_youtube AND analyze_gaps -> search_articles (parallel
     fan-out); both -> present_recommendations (fan-in; the operator.add reducer on
     recommendations makes this safe).
   - congratulate -> save_attempt; present_recommendations -> save_attempt -> END.
   - Return compiled graph.

3. main.py:
   - `python main.py` -> load .env, build graph, invoke with an empty-ish initial
     state, run the full flow.
   - `python main.py --history` -> read attempts/, print a table: attempt #, date,
     score %, pass/fail, gap topics; plus a simple trend line like
     "45% -> 60% -> 75% 📈". No quiz run in this mode.
   - `python main.py --graph` -> print the graph's mermaid diagram
     (compiled_graph.get_graph().draw_mermaid()) for visual verification.

4. Tests:
   - tests/test_save_attempt.py: writes correct JSON into tmp_path; sequential
     attempts get incrementing numbers.
   - tests/test_graph.py: build_graph() compiles; its node names match the list
     above; conditional routing function returns the right branch for
     passed=True/False. (Do NOT invoke the full graph here — that's step 07.)
   - tests/test_history.py: history rendering from two fabricated attempt files.

FINISH: `uv run pytest -q` fully green, and `uv run python main.py --graph` prints
a mermaid diagram without error.
