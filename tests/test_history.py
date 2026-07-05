"""Tests for the --history rendering in main.py.

Fabricated attempt files in a tmp_path are loaded and rendered; nothing here
runs the quiz. Covers ordering by attempt number, the table contents, the trend
arrow direction, and graceful handling of an empty/missing directory.
"""

import json
from pathlib import Path

from main import load_attempts, render_history, _trend_line


def _write_attempt(directory: Path, number: int, score: float, gaps: list[str],
                   passed: bool = False) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "attempt_number": number,
        "timestamp": f"2026-07-0{number}T09:00:00",
        "score": score,
        "passed": passed,
        "gap_topics": gaps,
    }
    (directory / f"attempt_{number}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_load_attempts_sorted_by_number(tmp_path):
    # Written out of order; load_attempts must return them 1 then 2.
    _write_attempt(tmp_path, 2, 0.75, ["tools"], passed=True)
    _write_attempt(tmp_path, 1, 0.45, ["overview", "graph_api"])

    attempts = load_attempts(str(tmp_path))
    assert [a["attempt_number"] for a in attempts] == [1, 2]


def test_render_history_table_and_trend(tmp_path):
    _write_attempt(tmp_path, 1, 0.45, ["overview", "graph_api"])
    _write_attempt(tmp_path, 2, 0.75, ["tools"], passed=True)

    out = render_history(load_attempts(str(tmp_path)))

    # Both attempts appear with their scores and pass/fail.
    assert "45%" in out
    assert "75%" in out
    assert "FAIL" in out
    assert "PASS" in out
    # Gap topics are listed for the failing attempt.
    assert "overview, graph_api" in out
    # Rising trend from 45% to 75%.
    assert "45% -> 75% 📈" in out


def test_missing_dir_renders_friendly_message(tmp_path):
    assert load_attempts(str(tmp_path / "nope")) == []
    out = render_history(load_attempts(str(tmp_path / "nope")))
    assert "No attempts yet" in out


def test_trend_line_directions():
    assert _trend_line([0.45, 0.6, 0.75]).endswith("📈")
    assert _trend_line([0.75, 0.5]).endswith("📉")
    assert _trend_line([0.5, 0.5]).endswith("➡️")
    assert _trend_line([0.5]).endswith("➡️")
    assert _trend_line([]) == ""
    # Percentages are rendered in order, arrow appended.
    assert _trend_line([0.45, 0.6, 0.75]).startswith("45% -> 60% -> 75%")
