# Phase 3 — SQLite/Postgres Multi-User + Free Cloud Deployment

Run this AFTER build2.sh (steps 08-12) has finished green.

## What it adds
- 13: SQLAlchemy storage — users + attempts tables. SQLite locally
      (sqlite:///quiz.db, zero config), Postgres in the cloud — switched purely
      by the DATABASE_URL secret. Includes a one-time script that imports your
      existing attempts/*.json history.
- 14: Multi-user auth — register/login (bcrypt-hashed passwords), per-user
      history, per-user retake bias, strict user isolation. CLI stays
      single-user ("local" user).
- 15: Protection for YOUR api keys — per-user daily quiz limit (default 5,
      configurable in topics.yaml) and a secrets layer that reads .env locally
      and st.secrets on Streamlit Community Cloud.
- 16: Deployment prep — requirements.txt (Streamlit Cloud installs from it),
      Postgres-compat pass, DB connectivity self-check, and docs/DEPLOYMENT.md:
      a numbered first-timer guide for Neon (free Postgres) + Streamlit
      Community Cloud (free hosting). Architecture + demo docs updated.
- 17: Final verification — two-user isolation, auth flow, rate limit, storage
      round-trip parity, full phase-1/2 regression.

## How to run (Git Bash, from the repo root)
```bash
# copy build3.sh AND the prompts3/ folder into the repo root, then VERIFY:
ls prompts3/        # must list 5 .md files (13..17)

git add -A && git commit -m "phase 2 complete"   # checkpoint first!
bash build3.sh
bash build3.sh 15   # resume from a failed step
```
build3.sh refuses to start if prompts3/ is missing (the phase-2 lesson),
if phase 2 files are absent, or if the current suite is red.

## After the build
```bash
uv run python src/migrate_attempts.py     # optional: import old JSON history
uv run streamlit run app.py               # local, SQLite, multi-user
```
Then follow docs/DEPLOYMENT.md to go live:
Neon (free Postgres, no expiry) + Streamlit Community Cloud (free hosting)
= $0/month hosting. Only per-quiz LLM tokens cost money — which is exactly
what the per-user daily limit protects.

## Costs & caveats recap
- Streamlit Community Cloud: free, public apps, sleeps when idle (~30s wake).
- Neon free tier: persistent Postgres, no 30-day expiry (unlike Render's free DB).
- Users share YOUR API keys -> keep the rate limit on.
