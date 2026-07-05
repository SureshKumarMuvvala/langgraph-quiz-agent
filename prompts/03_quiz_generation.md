ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Implement LLM-backed quiz generation.

1. src/llm.py:
   - `get_llm()` returning ChatAnthropic(model="claude-sonnet-4-6", temperature=0.7).
   - `generate_structured(prompt: str, schema: type[BaseModel]) -> BaseModel` using
     `.with_structured_output(schema)`. This is the ONLY place the app talks to the
     Anthropic API, so tests can monkeypatch this one function.

2. src/nodes/generate_quiz.py — `generate_quiz_node(state) -> dict`:
   - Build a question-allocation plan BEFORE calling the LLM (deterministic Python):
     * total = quiz.num_questions (20).
     * If state["previous_gaps"] is non-empty, allocate round(total * retake_gap_bias)
       questions across the gap topics (only those still enabled), the rest spread
       as evenly as possible across all enabled topics.
     * Otherwise spread all 20 as evenly as possible across enabled topics.
     * Difficulty mix across the whole set: ~30% recall, ~50% conceptual, ~20% code_reading
       (round sensibly so counts sum to 20).
   - Prompt the LLM ONCE with: the allocation plan (topic id + name + count + difficulties),
     strict instructions that content must stay within the LangGraph Python docs
     (https://docs.langchain.com/oss/python/langgraph/*), that code_reading questions must
     include a short realistic LangGraph snippet in the question text, that options must be
     plausible distractors, and that it must return the QuizSet schema.
   - Validate the response in Python: exactly 20 questions, every topic_id is enabled,
     per-topic counts match the plan (allow ±1 slack per topic), correct_index in range.
     If validation fails, retry the LLM call once with the validation errors appended;
     if it fails again, raise RuntimeError.
   - Shuffle question order before returning {"questions": [q.model_dump() for ...]}.

3. tests/test_generate_quiz.py — mock src.llm.generate_structured (never hit the network):
   - allocation math: 20 questions over 2 enabled topics -> 10/10; over 3 -> 7/7/6.
   - retake bias: previous_gaps=["graph_api"], bias 0.4 -> 8 questions on graph_api.
   - validation: mocked response with a disabled topic_id triggers exactly one retry,
     then RuntimeError if still bad.
   - happy path returns 20 serialized questions.

FINISH: `uv run pytest -q` fully green.
