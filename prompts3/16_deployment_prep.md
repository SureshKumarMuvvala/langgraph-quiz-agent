ORIENTATION (do this first): Read CLAUDE.md fully. Skim the repo. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Make the repo one-click deployable to Streamlit Community Cloud with Neon
Postgres, and write the step-by-step deployment guide.

1. Deployment artifacts:
   - requirements.txt at repo root generated from the project deps
     (`uv export --no-hashes --format requirements-txt > requirements.txt` or
     equivalent; verify it includes streamlit, sqlalchemy, psycopg2-binary,
     bcrypt, langgraph, langchain-anthropic, langchain-openai,
     google-api-python-client, tavily-python, pyyaml, python-dotenv, pydantic).
     Streamlit Community Cloud installs from requirements.txt — uv stays the
     local workflow; add a Makefile-style note or script scripts/export_reqs.sh
     to regenerate it, and a test asserting requirements.txt is non-empty and
     contains streamlit + sqlalchemy (drift guard).
   - .streamlit/config.toml: sensible theme + `[server] headless = true`.
   - Verify app start does NOT require the YouTube/Tavily/LLM keys until a quiz
     actually runs (lazy client construction) — cloud cold-start must not crash
     if a key is missing; the error should appear only when the feature is used.

2. Postgres-compat pass:
   - Grep src/db.py and src/storage.py for SQLite-only assumptions (e.g.
     datetime handling, JSON behavior, autoincrement quirks). Fix anything that
     would break on Postgres. Add a comment where behavior differs.
   - Add a lightweight connectivity self-check: on app start, try a trivial
     SELECT 1; on failure show st.error("Database unreachable — check
     DATABASE_URL in Streamlit secrets") instead of a stack trace.

3. docs/DEPLOYMENT.md — the guide (write it for a first-time deployer, numbered
   steps, exact button names where stable, no screenshots needed):
   a) Create free Neon project -> copy the pooled connection string ->
      note to use the postgresql:// scheme SQLAlchemy expects.
   b) Push repo to GitHub (public repo for the free tier).
   c) share.streamlit.io -> New app -> pick repo/branch -> main file app.py.
   d) App settings -> Secrets: paste DATABASE_URL + the API keys (TOML format,
      mirror secrets.toml.example).
   e) First-run checklist: register a user, take a quiz, check Neon dashboard
      shows rows in users/attempts.
   f) Operations notes: app sleeps when idle and takes ~30s to wake (normal on
      the free tier); the app is public — share the URL deliberately; how to
      update (git push -> auto redeploy); how the per-user daily limit protects
      your API spend; how to rotate a key.
   g) Local-vs-cloud matrix: where each secret lives, which DB is used, how to
      run against Neon locally for debugging (export DATABASE_URL).

4. Update docs/ARCHITECTURE.md: add the deployment view (Streamlit Community
   Cloud + Neon + external APIs) to the system-context mermaid diagram, and add
   users/attempts tables to the data section. Update docs/DEMO_GUIDE.md with a
   "live on the internet" beat: open the public URL on a phone, log in as a
   second user, show isolated history.

FINISH: `uv run pytest -q` fully green (including the requirements drift guard).
