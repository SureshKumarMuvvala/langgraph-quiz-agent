ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/, app.py, tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Protect the shared LLM/API keys with per-user rate limiting, and make
secrets work both locally (.env) and on Streamlit Community Cloud (st.secrets).

1. Rate limiting:
   - topics.yaml: add
       limits:
         quizzes_per_user_per_day: 5
     validated in src/config.py (positive int).
   - src/service.py: at the top of start_quiz, count the user's attempts created
     today (UTC) via a new storage function count_attempts_today(user_id).
     IMPORTANT: also count STARTED-but-unsubmitted sessions for that user today
     (track starts in an in-memory dict or a lightweight quiz_starts table —
     choose the simpler correct option and document it), otherwise a user could
     generate unlimited quizzes without submitting and burn tokens anyway.
     Over the limit -> raise a custom RateLimitExceeded with a friendly message
     including when they can try again.
   - UI: catch RateLimitExceeded and show st.warning, not a stack trace.
   - CLI: the "local" user is exempt (it's the owner's own machine) — implement
     via an exempt_user_ids or is_local flag, and say so in a comment.

2. Secrets resolution — src/secrets_util.py:
   - get_secret(name) -> str | None with precedence:
       a) os.environ (covers .env via load_dotenv)
       b) streamlit st.secrets if streamlit is importable AND has secrets
          (guard with try/except — must work when run outside streamlit,
          e.g. CLI and pytest).
   - Refactor src/llm.py and src/search_clients.py to use get_secret for
     ANTHROPIC_API_KEY, OPENAI_API_KEY, YOUTUBE_API_KEY, TAVILY_API_KEY,
     and src/db.py for DATABASE_URL. Error messages should now say
     'set it in .env (local) or in Streamlit secrets (cloud)'.
   - Create .streamlit/secrets.toml.example with all five keys and add
     .streamlit/secrets.toml to .gitignore.

3. Tests:
   - tests/test_rate_limit.py: 5 starts succeed, 6th raises; counter is
     per-user (user B unaffected); resets across a day boundary (freeze/patch
     the clock); local CLI user exempt.
   - tests/test_secrets.py: env beats st.secrets; works with streamlit absent
     (patch import); missing key returns None and produces the friendly error
     downstream.

4. Update CLAUDE.md ("## Limits & secrets"): the limit knob, the exemption, the
   get_secret precedence, and the rule that no module reads os.environ for keys
   directly anymore.

FINISH: `uv run pytest -q` fully green.
