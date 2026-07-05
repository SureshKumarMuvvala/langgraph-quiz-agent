"""load_config node — the graph's entry point.

Reads state: nothing (it's the first node).
Writes state: enabled_topics, attempt_number, previous_gaps.

It loads topics.yaml (validated via src.config), then inspects the attempts/
directory to compute the next attempt number and pull forward the knowledge
gaps from the most recent attempt so the quiz can bias toward them on a retake.

All filesystem access is funneled through the small helpers below so tests can
point them at a tmp_path instead of the repo's real files.
"""

import json
import re
from pathlib import Path

from src.config import enabled_topics, load_config, timer_settings
from src.state import QuizState

# Matches attempt_1.json, attempt_42.json, ... and captures the number.
_ATTEMPT_RE = re.compile(r"^attempt_(\d+)\.json$")


def _attempt_files(attempts_dir: str) -> list[tuple[int, Path]]:
    """Return (n, path) for every attempt_N.json in attempts_dir, sorted by n.

    Missing directory yields an empty list; non-matching files are ignored.
    """
    directory = Path(attempts_dir)
    if not directory.is_dir():
        return []

    found: list[tuple[int, Path]] = []
    for entry in directory.iterdir():
        match = _ATTEMPT_RE.match(entry.name)
        if match and entry.is_file():
            found.append((int(match.group(1)), entry))
    return sorted(found, key=lambda pair: pair[0])


def latest_attempt_number(attempts_dir: str = "attempts") -> int:
    """Highest N among attempt_N.json files, or 0 if there are none."""
    files = _attempt_files(attempts_dir)
    return files[-1][0] if files else 0


def previous_gaps(attempts_dir: str = "attempts") -> list[str]:
    """gap_topics from the most recent attempt file, or [] if none exist.

    Malformed JSON or a missing/oddly-typed gap_topics key degrades gracefully
    to an empty list — a fresh quiz simply won't be gap-biased.
    """
    files = _attempt_files(attempts_dir)
    if not files:
        return []

    _, latest = files[-1]
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []

    gaps = data.get("gap_topics") if isinstance(data, dict) else None
    if isinstance(gaps, list) and all(isinstance(g, str) for g in gaps):
        return gaps
    return []


def load_config_node(
    state: QuizState,
    *,
    config_path: str = "topics.yaml",
    attempts_dir: str = "attempts",
) -> dict:
    """Load config and prior-attempt context; seed the graph state.

    Reads state: none.
    Writes state: enabled_topics, attempt_number, previous_gaps, timer_enabled,
        time_limit_minutes, timer_grace_seconds (the last three drive the CLI's
        end-of-quiz enforcement and the service's live countdown).

    The keyword-only paths default to the repo layout for real runs; tests
    override them to point at a tmp_path.
    """
    config = load_config(config_path)
    timer = timer_settings(config)
    return {
        "enabled_topics": enabled_topics(config),
        "attempt_number": latest_attempt_number(attempts_dir) + 1,
        "previous_gaps": previous_gaps(attempts_dir),
        "timer_enabled": timer["enabled"],
        "time_limit_minutes": timer["minutes"],
        "timer_grace_seconds": timer["grace_seconds"],
    }
