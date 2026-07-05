"""Smoke tests for the Streamlit UI (app.py) via AppTest, with QuizService mocked.

These stay deliberately shallow — the real quiz/grading logic is covered by the
service tests. Here we only prove the app renders each screen without raising and
wires the start-quiz and results flows to the service. The service is mocked by
patching ``src.service.QuizService``; app.py re-imports it on every AppTest run,
so the patch is picked up.
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src import service as service_module

_APP = "app.py"

# Chart-heavy views pull in Altair/pyarrow on first render, which can exceed
# AppTest's stingy 3s default; give every run generous headroom.
_TIMEOUT = 30

_ENABLED = [{"id": "a", "name": "Topic A", "completed": True},
            {"id": "b", "name": "Topic B", "completed": True}]


def _questions(n: int = 20) -> list[dict]:
    """n public questions (answer key already stripped, as start_quiz returns)."""
    return [
        {
            "topic_id": "a" if i < n // 2 else "b",
            "difficulty": "conceptual",
            "question": f"Question {i}?",
            "options": ["opt0", "opt1", "opt2", "opt3"],
        }
        for i in range(n)
    ]


def _failing_results() -> dict:
    """A failing submit_answers payload with 3 video + 3 article recommendations."""
    recs = [
        {"kind": "video", "title": f"Video {i}", "url": f"https://youtu.be/v{i}",
         "channel": "Chan", "gap_topic_id": "b", "why": f"covers gap {i}"}
        for i in range(3)
    ] + [
        {"kind": "article", "title": f"Article {i}", "url": f"https://ex.com/a{i}",
         "gap_topic_id": "b", "why": f"explains gap {i}"}
        for i in range(3)
    ]
    return {
        "attempt_number": 1,
        "score": 0.55,
        "passed": False,
        "per_topic_accuracy": {"a": 1.0, "b": 0.1},
        "gap_topics": ["b"],
        "gap_summary": "Focus on Topic B fundamentals.",
        "wrong_questions": [
            {"topic_id": "b", "question": "Question 15?", "your_answer": "opt1",
             "correct_answer": "opt0", "correct_letter": "A",
             "explanation": "Because the docs say so."}
        ],
        "recommendations": recs,
    }


class _FakeService:
    """Canned stand-in for QuizService — no network, no API keys."""

    def __init__(self) -> None:
        self.submitted: list = []

    def start_quiz(self, provider=None) -> dict:
        return {
            "session_id": "sess-1",
            "attempt_number": 1,
            "questions": _questions(20),
            "enabled_topics": _ENABLED,
            "previous_gaps": [],
        }

    def submit_answers(self, session_id, answers) -> dict:
        self.submitted.append((session_id, answers))
        return _failing_results()

    def history(self) -> list[dict]:
        return []


def _click(at: AppTest, label: str) -> None:
    """Click the first button whose label matches, then rerun the app."""
    for button in at.button:
        if button.label == label:
            button.click().run()
            return
    raise AssertionError(f"button {label!r} not found; have {[b.label for b in at.button]}")


def test_app_loads_home_without_exception():
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()
    assert not at.exception
    assert any("LangGraph Quiz Agent" in t.value for t in at.title)
    # Provider radio present with both options.
    assert at.radio[0].options == ["anthropic", "openai"]


def test_start_button_enters_20_question_quiz(monkeypatch):
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()

    _click(at, "Start quiz")

    assert not at.exception
    assert at.session_state["view"] == "quiz"
    assert len(at.session_state["questions"]) == 20
    # A question is being rendered with its 4 options in a radio.
    assert at.radio[0].options == ["0", "1", "2", "3"] or len(at.radio[0].options) == 4


def test_results_view_shows_three_plus_three_recommendations():
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT)
    at.session_state["view"] = "results"
    at.session_state["results"] = _failing_results()
    at.session_state["start_meta"] = {"enabled_topics": _ENABLED, "previous_gaps": []}
    at.run()

    assert not at.exception

    subheaders = [s.value for s in at.subheader]
    assert "🎬 Recommended videos" in subheaders
    assert "📄 Recommended articles" in subheaders

    markdown_blob = " ".join(m.value for m in at.markdown)
    for i in range(3):
        assert f"Video {i}" in markdown_blob
        assert f"Article {i}" in markdown_blob

    # Failing banner surfaced as an error, not a stack trace.
    assert any("FAILED" in e.value for e in at.error)


def test_history_view_empty_state(monkeypatch):
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT)
    at.session_state["view"] = "history"
    at.run()
    assert not at.exception
    assert any("No attempts yet" in i.value for i in at.info)
