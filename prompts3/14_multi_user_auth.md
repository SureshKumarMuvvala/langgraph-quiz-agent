ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/db.py, src/storage.py, src/service.py, app.py, tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Add multi-user login/registration so each person gets their own quiz
history, retake bias, and recommendations.

1. `uv add bcrypt`. src/auth.py:
   - register_user(username, display_name, password) -> user dict.
     Validation: username 3-30 chars, lowercase alnum + underscore; password
     min 8 chars; duplicate username -> ValueError with friendly message.
     Hash with bcrypt (never store plaintext; never log passwords).
   - authenticate(username, password) -> user dict | None (constant-ish time:
     always run a bcrypt check even for unknown usernames to avoid user
     enumeration timing).
   - get_user(user_id) -> dict.
   All DB access via new functions added to src/storage.py.

2. Streamlit UI (app.py):
   - Not-logged-in view: two tabs "Log in" / "Register" with st.form; on success
     store {"user_id", "display_name"} in st.session_state and rerun.
   - Logged-in: sidebar shows "👤 <display_name>" and a "Log out" button that
     clears session state.
   - EVERY QuizService call now passes st.session_state user_id. History page
     shows only the logged-in user's attempts. Home greets the user and shows
     their latest score if any.
   - Gate all quiz/history views behind login.

3. CLI (main.py): keep single-user simplicity — always the "local" user (id from
   storage lookup, not hardcoded 1). Add a note in --help.

4. IMPORTANT retake-bias check: load_config's previous_gaps must come from the
   LOGGED-IN user's latest attempt only. Add a test proving user B's first quiz
   has NO bias even after user A failed one.

5. Tests (tests/test_auth.py + AppTest updates):
   - register + authenticate happy path; wrong password -> None; duplicate
     username -> ValueError; weak password rejected.
   - password_hash present in DB, plaintext nowhere.
   - per-user isolation: history(user_a) never contains user_b attempts.
   - AppTest smoke: unauthenticated app shows login, not the quiz.

6. Update CLAUDE.md ("## Auth"): bcrypt only, storage-mediated, session_state
   keys used, and the per-user isolation rule (any query touching attempts MUST
   filter by user_id).

FINISH: `uv run pytest -q` fully green.
