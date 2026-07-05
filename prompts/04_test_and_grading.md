ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Implement the interactive test loop, grading, and gap analysis.

1. src/nodes/administer_test.py — `administer_test_node(state) -> dict`:
   - CLI loop: for each question show "Q3/20 [topic name]", the question text
     (render code snippets as-is), options labeled A-D.
   - Accept a/b/c/d (case-insensitive). Invalid input -> re-prompt. 'q' -> confirm,
     then raise SystemExit cleanly.
   - Route ALL input through a single injectable function (e.g. module-level
     `input_fn=input`) so tests can feed scripted answers without a TTY.
   - Return {"user_answers": [...]} as indices 0-3.

2. src/nodes/grade.py — `grade_node(state) -> dict`:
   - Compute overall score (fraction correct) and per_topic_accuracy
     (topic_id -> fraction correct among that topic's questions).
   - passed = score >= pass_threshold (read threshold via config; pass it through
     state or reload — pick one and be consistent).
   - Print a results table: overall %, then per-topic rows with counts.
   - Then print every WRONG question with the user's answer, the correct answer,
     and the stored explanation.
   - Return {"score", "per_topic_accuracy", "passed"}.

3. src/nodes/analyze_gaps.py — `analyze_gaps_node(state) -> dict`:
   - gap_topics = topic_ids with per-topic accuracy < gap_topic_threshold,
     ranked worst-first (tie-break: more questions missed first).
   - gap_summary: call src.llm.generate_structured OR a plain LLM text call
     (add `generate_text(prompt) -> str` to src/llm.py) with the wrong questions'
     text + topics, asking for a 3-5 sentence plain-English description of what
     the learner specifically misunderstands (this later drives search queries).
   - Return {"gap_topics", "gap_summary"}.

4. Tests (all offline):
   - tests/test_administer.py: scripted inputs including one invalid entry that
     gets re-prompted; answers map to correct indices.
   - tests/test_grade.py: crafted 20-question set + answers giving a known 55%
     score and known per-topic accuracies; passed flips correctly at exactly 70%
     (14/20 passes, 13/20 fails).
   - tests/test_gaps.py: mock the LLM; accuracies {a:0.5, b:0.9, c:0.3} with
     threshold 0.6 -> gap_topics == ["c","a"].

FINISH: `uv run pytest -q` fully green.
