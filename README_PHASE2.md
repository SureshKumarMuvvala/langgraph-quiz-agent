# Phase 2 — Multi-provider LLM + Streamlit UI + Demo Docs

Run this AFTER build.sh (steps 01-07) has finished green.

## What it adds
- 08: Provider abstraction — choose Anthropic (claude-sonnet-4-6) or OpenAI
      (gpt-4o-mini) via CLI flag, env var LLM_PROVIDER, or topics.yaml. Only the
      selected provider's API key is required.
- 09: QuizService — splits the flow into start_quiz / submit_answers so a web UI
      can drive it (no blocking input()). CLI + graph keep working unchanged.
- 10: Streamlit UI — start screen with topic progress + provider selector,
      one-question-at-a-time quiz, results with score/gaps/wrong-answer review,
      3 video + 3 article recommendation cards, history page with score trend.
- 11: Demo docs — docs/ARCHITECTURE.md (system context, LangGraph flow, sequence
      diagram, state tables, design decisions), docs/SITEMAP.md (UI map with
      per-screen detail), docs/DEMO_GUIDE.md (5-7 min presentation script + Q&A prep).
- 12: Final verification — provider parity, UI-to-service integration, misconfig
      handling, phase-1 regression check, docs-vs-code cross-check.

## How to run (Git Bash, from the repo root)
```bash
# copy build2.sh and prompts2/ into the repo root, then:
git add -A && git commit -m "phase 1 complete"   # checkpoint first!
bash build2.sh          # all steps
bash build2.sh 10       # resume from a failed step
```

The script pre-flights by running the phase-1 test suite; it refuses to start on
a red codebase.

## New key (only if you pick OpenAI)
Add to .env:
  OPENAI_API_KEY=sk-...        # platform.openai.com
The build itself needs no keys (everything mocked); keys are runtime-only.

## After the build
```bash
uv run streamlit run app.py                      # web UI
uv run python main.py --provider openai          # CLI with GPT-4o mini
uv run python main.py --provider anthropic       # CLI with Claude
```
Demo from docs/DEMO_GUIDE.md.
