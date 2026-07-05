# LangGraph Quiz Agent — Autonomous Build Starter Kit

This kit contains everything needed for Claude Code to build the quiz agent
autonomously, one feature per fresh session (clean context every step; CLAUDE.md
persists as project memory).

## Contents
- `CLAUDE.md` — project constitution, re-read by every session
- `topics.yaml` — course-progress config (flip `completed` flags as you learn)
- `prompts/01..07_*.md` — one self-contained build prompt per feature
- `build.sh` — the autonomous runner (fresh `claude -p` session per prompt,
  pytest gate between steps, halts on any failure)

## Run it
```bash
# 1. Unzip into a new folder, then:
cd langgraph-quiz-agent-starter
git init && git add -A && git commit -m "starter kit"

# 2. Make sure Claude Code is installed & authenticated:
claude --version

# 3. Launch the autonomous build (~7 steps):
bash build.sh

# Resume from a specific step if one fails, e.g.:
bash build.sh 04
```

Build-time note: all tests are mocked, so the BUILD needs no API keys.
At RUNTIME you need three keys in `.env` (created from `.env.example`):
- ANTHROPIC_API_KEY — console.anthropic.com
- YOUTUBE_API_KEY — Google Cloud Console -> enable "YouTube Data API v3" -> create API key (free tier: 10,000 units/day)
- TAVILY_API_KEY — tavily.com (free tier available)

## After the build
```bash
uv run python main.py            # take the 20-question quiz
uv run python main.py --history  # score trend across attempts
uv run python main.py --graph    # mermaid diagram of the agent
```

## Tips
- Watch `build_logs/*.json` during the first run.
- Semi-autonomous is the smart default for a learning assignment: let steps
  01-02 run, skim the code, then let the rest go.
- If a step fails its pytest gate, open the code, fix or just re-run that step:
  the next fresh session always starts by repairing a red suite (it's in every
  prompt's orientation block).
