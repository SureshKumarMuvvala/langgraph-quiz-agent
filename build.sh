#!/usr/bin/env bash
# Autonomous build: runs each prompt in prompts/ as a FRESH headless Claude Code
# session (equivalent to /clear between features — CLAUDE.md persists because
# every session re-reads it). Halts immediately if a step errors or tests fail.
#
# Prereqs:
#   - Claude Code installed and authenticated (`claude` on PATH)
#   - Run from the repo root (where CLAUDE.md lives)
#   - .env created from .env.example (keys only needed at RUNTIME, not build time
#     — tests are mocked — but create it now anyway)
#
# Usage:
#   bash build.sh          # run all steps
#   bash build.sh 04       # resume from step 04 onward

set -euo pipefail

START_FROM="${1:-01}"

# Scoped tool allowlist — deliberately NOT --dangerously-skip-permissions.
TOOLS="Read,Write,Edit,Glob,Grep,Bash(uv:*),Bash(python:*),Bash(python3:*),Bash(pytest:*),Bash(mkdir:*),Bash(ls:*),Bash(cat:*),Bash(touch:*),Bash(mv:*),Bash(cp:*)"

LOG_DIR="build_logs"
mkdir -p "$LOG_DIR"

for prompt_file in prompts/*.md; do
  step=$(basename "$prompt_file" .md)
  num="${step%%_*}"

  # Skip steps before the resume point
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
    --max-turns 50 \
    --output-format json \
    > "$LOG_DIR/$step.json" \
    || { echo "❌ Claude Code step $step exited non-zero. See $LOG_DIR/$step.json"; exit 1; }

  # Verification gate: the next fresh session must inherit a GREEN codebase.
  if [ -f "pyproject.toml" ] && [ -d "tests" ]; then
    echo "-- gate: running test suite..."
    uv run pytest -q \
      || { echo "❌ Tests failing after $step — build halted. Fix, then: bash build.sh $num"; exit 1; }
  fi

  echo "✅ $step complete"
done

echo ""
echo "🎉 Full build complete."
echo "   Take the quiz:   uv run python main.py"
echo "   Score history:   uv run python main.py --history"
