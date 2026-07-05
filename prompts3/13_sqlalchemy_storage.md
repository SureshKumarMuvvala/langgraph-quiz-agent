ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ (especially service.py, nodes/save_attempt.py, nodes/load_config.py) and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Replace file-based attempt storage with a SQLAlchemy layer that runs on
SQLite locally and Postgres in the cloud, selected purely by DATABASE_URL.

1. `uv add sqlalchemy`. Also `uv add psycopg2-binary` (needed only when
   DATABASE_URL is Postgres; import it lazily / let SQLAlchemy load the driver).

2. src/db.py:
   - `get_engine()` reading DATABASE_URL from env (via python-dotenv), default
     "sqlite:///quiz.db". Cache the engine (module-level singleton, resettable
     for tests via `reset_engine()`).
   - Declarative models:
     * User: id (int pk), username (str, unique, indexed), password_hash (str),
       display_name (str), created_at (datetime).
     * Attempt: id (int pk), user_id (fk -> users.id, indexed),
       attempt_number (int, per-user sequence), created_at (datetime),
       score (float), passed (bool), per_topic_accuracy (JSON),
       gap_topics (JSON), gap_summary (text), wrong_questions (JSON),
       recommendations (JSON). Use sqlalchemy JSON type (works on SQLite and
       Postgres).
   - `init_db()` creating tables (Base.metadata.create_all). Call it lazily on
     first use so the app never needs a manual migration step.

3. src/storage.py — repository functions (ALL data access goes through here;
   nothing else may import the models or engine):
   - save_attempt(user_id, payload: dict) -> int (assigns next per-user
     attempt_number atomically)
   - latest_attempt(user_id) -> dict | None
   - list_attempts(user_id) -> list[dict] (oldest first)
   - next_attempt_number(user_id) -> int
   All return plain dicts shaped exactly like the old attempt_N.json payloads so
   downstream code changes stay minimal.

4. Refactor:
   - src/nodes/save_attempt.py and src/nodes/load_config.py: swap the file I/O
     helpers for src/storage.py calls. They need a user_id — add `user_id: int`
     to QuizState (default single-user id 1 for the CLI path; step 14 wires real
     users). Create the default CLI user lazily if missing (username "local",
     display_name "Local user").
   - QuizService: start_quiz/submit_answers/history gain a user_id parameter
     (default 1 so existing callers keep working).
   - main.py --history reads from storage.

5. One-time migration: src/migrate_attempts.py — script that imports any
   existing attempts/attempt_N.json files into the DB for user 1 (idempotent:
   skip if that attempt_number already exists for the user), then prints a
   summary. Do NOT delete the JSON files. Mention it in README.

6. Tests (tests/test_storage.py + update affected tests):
   - Use DATABASE_URL=sqlite:///:memory: (or tmp_path file) with reset_engine()
     in a fixture.
   - per-user attempt numbering: user A gets 1,2; user B independently gets 1.
   - latest_attempt returns the newest by attempt_number.
   - migration script imports two fabricated JSON files, is idempotent on rerun.
   - the full service flow (mocked LLM/search) persists to the DB and history()
     reads it back.
   - REMOVE/adapt old file-based persistence tests; keep their assertions'
     spirit against the DB. Everything else must pass unchanged.

7. Update CLAUDE.md: "## Storage" section — repository pattern, DATABASE_URL
   convention (sqlite local / postgres cloud), rule that only src/storage.py
   touches the DB.

FINISH: `uv run pytest -q` fully green. Add quiz.db to .gitignore.
