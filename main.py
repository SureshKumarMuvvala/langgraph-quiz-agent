"""CLI entrypoint for the LangGraph quiz agent.

Three modes:

    python main.py            run the full quiz flow (load .env, build & invoke)
    python main.py --history  print a table + score trend of past attempts
    python main.py --graph    print the compiled graph's mermaid diagram

The history helpers (`load_attempts`, `render_history`) are pure and importable
so they can be tested against fabricated attempt files without a quiz run.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

# Matches attempt_1.json, attempt_42.json, ... and captures the number.
_ATTEMPT_RE = re.compile(r"^attempt_(\d+)\.json$")


def load_attempts(attempts_dir: str = "attempts") -> list[dict]:
    """Load every attempt_N.json in `attempts_dir`, sorted by attempt number.

    A missing directory or an unreadable/malformed file degrades gracefully:
    the directory yields [] and any bad file is skipped rather than crashing the
    history view.
    """
    directory = Path(attempts_dir)
    if not directory.is_dir():
        return []

    numbered: list[tuple[int, dict]] = []
    for entry in directory.iterdir():
        match = _ATTEMPT_RE.match(entry.name)
        if not (match and entry.is_file()):
            continue
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(data, dict):
            numbered.append((int(match.group(1)), data))

    return [data for _, data in sorted(numbered, key=lambda pair: pair[0])]


def _trend_line(scores: list[float]) -> str:
    """Render a score progression like '45% -> 60% -> 75% 📈'.

    The trailing arrow compares the last score to the first: 📈 improving, 📉
    declining, ➡️ flat. Empty input yields an empty string.
    """
    if not scores:
        return ""
    parts = " -> ".join(f"{s:.0%}" for s in scores)
    if len(scores) < 2 or scores[-1] == scores[0]:
        arrow = "➡️"
    elif scores[-1] > scores[0]:
        arrow = "📈"
    else:
        arrow = "📉"
    return f"{parts} {arrow}"


def render_history(attempts: list[dict]) -> str:
    """Render past attempts as a table plus a score trend line.

    Columns: attempt #, date, score %, pass/fail, gap topics. Returns a single
    printable string; an empty list produces a friendly "no attempts" message.
    """
    if not attempts:
        return "No attempts yet — run `python main.py` to take the quiz."

    header = f"{'#':>3}  {'Date':<19}  {'Score':>6}  {'Result':<6}  Gap topics"
    lines = [header, "-" * len(header)]

    for attempt in attempts:
        number = attempt.get("attempt_number", "?")
        # Show just the date/minute, not microseconds, if it's an ISO timestamp.
        timestamp = str(attempt.get("timestamp", ""))[:19]
        score = attempt.get("score", 0.0)
        passed = attempt.get("passed", False)
        result = "PASS" if passed else "FAIL"
        gaps = attempt.get("gap_topics") or []
        gaps_text = ", ".join(gaps) if gaps else "—"
        lines.append(
            f"{number:>3}  {timestamp:<19}  {score:>6.0%}  {result:<6}  {gaps_text}"
        )

    scores = [a.get("score", 0.0) for a in attempts]
    lines.append("")
    lines.append(f"Trend: {_trend_line(scores)}")
    return "\n".join(lines)


def _run_history(attempts_dir: str = "attempts") -> None:
    """Print the attempt history table (the --history mode)."""
    print(render_history(load_attempts(attempts_dir)))


def _run_graph() -> None:
    """Print the compiled graph's mermaid diagram (the --graph mode)."""
    from src.graph import build_graph

    print(build_graph().get_graph().draw_mermaid())


def _run_quiz(provider: str | None = None) -> None:
    """Load .env, build the graph, and run the full quiz flow (default mode).

    `provider` (from --provider) overrides the LLM provider before the graph
    runs; None leaves resolution to LLM_PROVIDER / topics.yaml / the default.
    """
    from dotenv import load_dotenv

    from src import llm
    from src.graph import build_graph

    load_dotenv()
    if provider is not None:
        llm.set_provider(provider)
    name = llm.resolve_provider()
    print(f"LLM provider: {name} ({llm.provider_model()})")
    graph = build_graph()
    # load_config seeds enabled_topics/attempt_number/previous_gaps; the
    # recommendations reducer starts from an empty list.
    graph.invoke({"recommendations": []})


def main(argv: list[str] | None = None) -> None:
    """Parse CLI args and dispatch to the quiz, history, or graph mode."""
    parser = argparse.ArgumentParser(
        description="LangGraph quiz agent — quiz yourself on completed topics."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--history",
        action="store_true",
        help="print a table of past attempts and a score trend (no quiz run)",
    )
    group.add_argument(
        "--graph",
        action="store_true",
        help="print the graph's mermaid diagram for visual verification",
    )
    parser.add_argument(
        "--provider",
        choices=["anthropic", "openai"],
        default=None,
        help="override the LLM provider for this run (default: from topics.yaml)",
    )
    args = parser.parse_args(argv)

    if args.history:
        _run_history()
    elif args.graph:
        _run_graph()
    else:
        _run_quiz(args.provider)


if __name__ == "__main__":
    main()
