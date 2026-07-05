#!/usr/bin/env bash
# PHASE 3 autonomous build — run AFTER build2.sh (steps 08-12) has completed.
# Adds: SQLAlchemy storage (SQLite local / Postgres cloud), multi-user auth,
# per-user rate limiting, and Streamlit Community Cloud + Neon deployment prep.
#
# Same design as before: fresh headless Claude Code session per prompt
# (clean context; CLAUDE.md persists), pytest gate between steps.
#
# Usage (from repo root, in Git Bash):
#   bash build3.sh          # run all phase-3 steps (13-17)
#   bash build3.sh 15       # resume from step 15

set -euo pipefail

START_FROM="${1:-13}"

TOOLS="Read,Write,Edit,Glob,Grep,Bash(uv:*),Bash(python:*),Bash(python3:*),Bash(pytest:*),Bash(streamlit:*),Bash(alembic:*),Bash(mkdir:*),Bash(ls:*),Bash(cat:*),Bash(touch:*),Bash(mv:*),Bash(cp:*)"

LOG_DIR="build_logs"
mkdir -p "$LOG_DIR"

# Pre-flight 1: phase 2 must exist.
if [ ! -f "app.py" ] || [ ! -f "src/service.py" ]; then
  echo "❌ app.py / src/service.py not found — phase 2 (build2.sh) must complete first."
  exit 1
fi

# Pre-flight 2: prompts must be present (learned this the hard way in phase 2).
shopt -s nullglob
prompt_files=(prompts3/*.md)
if [ ${#prompt_files[@]} -eq 0 ]; then
  echo "❌ No prompt files found in prompts3/ — copy the prompts3 folder into the repo root first."
  exit 1
fi
echo "-- found ${#prompt_files[@]} prompt files: ${prompt_files[*]}"

# Pre-flight 3: suite must be green.
echo "-- pre-flight: verifying phase-2 suite is green..."
uv run pytest -q || { echo "❌ Tests failing. Fix before running phase 3."; exit 1; }

for prompt_file in "${prompt_files[@]}"; do
  step=$(basename "$prompt_file" .md)
  num="${step%%_*}"

  if [[ "$num" < "$START_FROM" ]]; then
    echo "-- skipping $step"
    continue
  fi

  echo ""
  echo "════════════════════════════════════════"
  echo "  STEP $step  ($(date '+%H:%M:%S'))"
  echo "════════════════════════════════════════"

  claude -p "$(cat "$prompt_file")" \
    --allowedTools "$TOOLS" \
    --max-turns 60 \
    --output-format json \
    > "$LOG_DIR/$step.json" \
    || { echo "❌ Claude Code step $step exited non-zero. See $LOG_DIR/$step.json"; exit 1; }

  echo "-- gate: running full test suite..."
  uv run pytest -q \
    || { echo "❌ Tests failing after $step — build halted. Fix, then: bash build3.sh $num"; exit 1; }

  echo "✅ $step complete"
done

echo ""
echo "🎉 Phase 3 complete."
echo "   Local (SQLite):  uv run streamlit run app.py"
echo "   Deploy guide:    docs/DEPLOYMENT.md  (Streamlit Community Cloud + Neon Postgres)"
