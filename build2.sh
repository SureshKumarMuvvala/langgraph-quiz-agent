#!/usr/bin/env bash
# PHASE 2 autonomous build — run AFTER build.sh (steps 01-07) has completed.
# Adds: multi-provider LLM (Anthropic OR OpenAI gpt-4o-mini), a Streamlit UI,
# and demo-ready architecture docs (diagrams + sitemap + demo guide).
#
# Same design as build.sh: each prompt runs in a FRESH headless Claude Code
# session (clean context per feature; CLAUDE.md persists), with a pytest gate
# between steps. Halts on any failure.
#
# Usage (from repo root, in Git Bash):
#   bash build2.sh          # run all phase-2 steps (08-12)
#   bash build2.sh 10       # resume from step 10

set -euo pipefail

START_FROM="${1:-08}"

# Same scoped allowlist as phase 1, plus streamlit for the UI smoke checks.
TOOLS="Read,Write,Edit,Glob,Grep,Bash(uv:*),Bash(python:*),Bash(python3:*),Bash(pytest:*),Bash(streamlit:*),Bash(mkdir:*),Bash(ls:*),Bash(cat:*),Bash(touch:*),Bash(mv:*),Bash(cp:*)"

LOG_DIR="build_logs"
mkdir -p "$LOG_DIR"

# Sanity: phase 1 must exist and be green before we build on it.
if [ ! -f "src/graph.py" ]; then
  echo "❌ src/graph.py not found — phase 1 (build.sh) must complete first."
  exit 1
fi
echo "-- pre-flight: verifying phase-1 suite is green..."
uv run pytest -q || { echo "❌ Phase-1 tests failing. Fix before running phase 2."; exit 1; }

for prompt_file in prompts2/*.md; do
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
    || { echo "❌ Tests failing after $step — build halted. Fix, then: bash build2.sh $num"; exit 1; }

  echo "✅ $step complete"
done

echo ""
echo "🎉 Phase 2 complete."
echo "   CLI quiz:        uv run python main.py                (add --provider openai|anthropic)"
echo "   Web UI:          uv run streamlit run app.py"
echo "   Demo docs:       docs/ARCHITECTURE.md, docs/SITEMAP.md, docs/DEMO_GUIDE.md"
