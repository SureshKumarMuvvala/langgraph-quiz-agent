ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/ to see what already exists. Run `uv run pytest -q`; if anything fails, fix it BEFORE starting new work. This is a fresh session with no memory of previous ones — the code and tests are the ground truth.

TASK: Implement configuration loading and the load_config node.

1. src/config.py:
   - `load_config(path="topics.yaml") -> dict` — parse YAML, validate structure:
     * `quiz` block must contain num_questions, pass_threshold, gap_topic_threshold,
       retake_gap_bias, num_videos, num_articles with sane types/ranges.
     * every topic must have id (str, unique), name (str), completed (bool).
     * Raise ValueError with a helpful message on any violation.
   - `enabled_topics(config) -> list[dict]` — only topics with completed=True.
     Raise ValueError("No topics marked completed...") if the list is empty.

2. src/nodes/load_config.py:
   - Node function `load_config_node(state: QuizState) -> dict` that:
     * loads topics.yaml,
     * reads attempts/ to determine attempt_number (highest N in attempt_N.json, +1; 1 if none),
     * loads previous_gaps from the most recent attempt file's "gap_topics" key ([] if none),
     * returns {"enabled_topics": ..., "attempt_number": ..., "previous_gaps": ...}.
   - File I/O must go through small helper functions so tests can point them at tmp_path.

3. tests/test_config.py:
   - happy path parses the real topics.yaml at repo root,
   - flipping a completed flag in a temp YAML changes enabled_topics,
   - empty enabled list raises,
   - malformed quiz block raises,
   - attempt numbering: empty dir -> 1; dir with attempt_1.json and attempt_2.json -> 3,
     and previous_gaps come from attempt_2.json.

FINISH: `uv run pytest -q` fully green. Do not implement quiz generation yet.
