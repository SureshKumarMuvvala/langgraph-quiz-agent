"""Smoke tests for the Streamlit UI (app.py) via AppTest, with QuizService mocked.

These stay deliberately shallow — the real quiz/grading logic is covered by the
service tests. Here we only prove the app renders each screen without raising and
wires the start-quiz and results flows to the service. The service is mocked by
patching ``src.service.QuizService``; app.py re-imports it on every AppTest run,
so the patch is picked up.
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src import config as config_module
from src import llm as llm_module
from src import service as service_module

_APP = "app.py"

# Chart-heavy views pull in Altair/pyarrow on first render, which can exceed
# AppTest's stingy 3s default; give every run generous headroom.
_TIMEOUT = 30

_ENABLED = [{"id": "a", "name": "Topic A", "completed": True},
            {"id": "b", "name": "Topic B", "completed": True}]

# A known-flag config for the Home summary + Course-progress grouping tests
# (patched in via config_module.load_config). Two completed (x, z), one not (y).
_FAKE_CONFIG = {
    "quiz": {"num_questions": 20, "num_videos": 3, "num_articles": 3,
             "pass_threshold": 0.7, "gap_topic_threshold": 0.6,
             "retake_gap_bias": 0.4},
    "llm": {"provider": "anthropic"},
    "topics": [
        {"id": "x", "name": "First topic", "completed": True},
        {"id": "y", "name": "Extra topic", "completed": False},
        {"id": "z", "name": "Third topic", "completed": True},
    ],
}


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
        "search_errors": [],
    }


def _failing_results_youtube_down() -> dict:
    """Failing payload where the YouTube search failed: no videos, 3 articles."""
    results = _failing_results()
    results["recommendations"] = [
        r for r in results["recommendations"] if r["kind"] == "article"
    ]
    results["search_errors"] = [
        {"kind": "video", "source": "youtube",
         "message": "RuntimeError: Missing required environment variable YOUTUBE_API_KEY."}
    ]
    return results


class _FakeService:
    """Canned stand-in for QuizService — no network, no API keys."""

    def __init__(self) -> None:
        self.submitted: list = []
        self.started_with: list = []

    def start_quiz(self, provider=None) -> dict:
        self.started_with.append(provider)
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


class _FakeTimerService(_FakeService):
    """Like _FakeService but start_quiz returns a backend-enabled timer block.

    The deadline is a fixed, far-future tz-aware ISO so ``seconds_remaining``
    always computes a large positive value under AppTest's real wall clock — the
    countdown renders (never auto-submits) regardless of when the test runs.
    """

    def start_quiz(self, provider=None) -> dict:
        payload = super().start_quiz(provider)
        payload["timer"] = {
            "enabled": True,
            "minutes": 20,
            "deadline_utc_iso": "2999-01-01T00:00:00+00:00",
            "seconds_remaining": 20 * 60,
        }
        return payload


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
    # Redesign: the title now lives in the hero HTML block (st.markdown), not an
    # st.title, so assert on the rendered markdown rather than at.title.
    home_markdown = " ".join(m.value for m in at.markdown)
    assert "LangGraph Quiz Agent" in home_markdown
    # Provider selector now lives in the sidebar, not on Home.
    assert at.selectbox[0].options == ["anthropic", "openai"]
    # Home is lean: compact summary + Start button, but NOT the full checklist.
    captions = " ".join(c.value for c in at.caption)
    assert "topics completed" in captions
    assert any(b.label == "Start quiz" for b in at.button)
    # Full per-topic checklist (topic names) is only on the Course-progress page.
    everything = captions + " ".join(m.value for m in at.markdown)
    assert "StateGraph, nodes" not in everything


def test_home_no_longer_renders_full_topic_checklist(monkeypatch):
    monkeypatch.setattr(config_module, "load_config", lambda *a, **k: _FAKE_CONFIG)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()
    assert not at.exception
    markdown_blob = " ".join(m.value for m in at.markdown)
    # No "✅ **id** — name" checklist rows on Home.
    assert "— Extra topic" not in markdown_blob
    # But the compact summary lists the enabled topic ids.
    captions = " ".join(c.value for c in at.caption)
    assert "cover:" in captions and "x" in captions


def test_course_progress_page_groups_topics(monkeypatch):
    monkeypatch.setattr(config_module, "load_config", lambda *a, **k: _FAKE_CONFIG)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT)
    at.session_state["view"] = "progress"
    at.run()
    assert not at.exception

    subheaders = [s.value for s in at.subheader]
    # Two completed (x, z), one not covered (y).
    assert any("Completed (2)" in s for s in subheaders)
    assert any("Not yet covered (1)" in s for s in subheaders)

    markdown_blob = " ".join(m.value for m in at.markdown)
    for tid in ("x", "y", "z"):
        assert tid in markdown_blob


def test_sidebar_provider_selectbox_default_and_flows_into_start(monkeypatch):
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    llm_module.set_provider(None)  # clear any leaked runtime override
    monkeypatch.setenv("LLM_PROVIDER", "openai")  # drives the resolved default
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()

    assert at.selectbox[0].options == ["anthropic", "openai"]
    # Default resolves from precedence (LLM_PROVIDER env) via src.llm.
    assert at.session_state["provider"] == "openai"

    _click(at, "Start quiz")
    assert not at.exception
    # The sidebar choice is what reaches start_quiz.
    assert at.session_state["service"].started_with == ["openai"]


def test_changing_provider_selectbox_updates_session_state(monkeypatch):
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    llm_module.set_provider(None)  # clear any leaked runtime override
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()

    at.selectbox[0].set_value("openai").run()
    assert not at.exception
    assert at.session_state["provider"] == "openai"

    _click(at, "Start quiz")
    assert at.session_state["service"].started_with == ["openai"]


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

    # Redesign: a fail is reframed supportively — the headline becomes the
    # study-plan message (was "FAILED"), and the score text is still shown.
    assert any("study plan" in h.value.lower() for h in at.header)
    assert "55%" in markdown_blob  # score stat pill
    # A slim danger banner still surfaces the fail as an st.error (no stack trace).
    assert any("below the 70% pass mark" in e.value for e in at.error)


def test_results_empty_video_section_shows_failure_notice_not_bare_header():
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT)
    at.session_state["view"] = "results"
    at.session_state["results"] = _failing_results_youtube_down()
    at.session_state["start_meta"] = {"enabled_topics": _ENABLED, "previous_gaps": []}
    at.run()

    assert not at.exception

    # Both section headers still render...
    subheaders = [s.value for s in at.subheader]
    assert "🎬 Recommended videos" in subheaders
    assert "📄 Recommended articles" in subheaders

    # ...but the empty video section shows a WHY notice, not a bare header.
    infos = " ".join(i.value for i in at.info)
    assert "YouTube search failed" in infos
    assert "YOUTUBE_API_KEY" in infos

    # The independent article search still rendered its three cards.
    markdown_blob = " ".join(m.value for m in at.markdown)
    for i in range(3):
        assert f"Article {i}" in markdown_blob


def _passing_results() -> dict:
    """A passing submit_answers payload (no gaps, no recommendations)."""
    return {
        "attempt_number": 2,
        "score": 0.85,
        "passed": True,
        "per_topic_accuracy": {"a": 1.0, "b": 0.7},
        "gap_topics": [],
        "gap_summary": "",
        "wrong_questions": [],
        "recommendations": [],
        "search_errors": [],
    }


def test_results_pass_shows_pass_headline():
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT)
    at.session_state["view"] = "results"
    at.session_state["results"] = _passing_results()
    at.session_state["start_meta"] = {"enabled_topics": _ENABLED, "previous_gaps": []}
    at.run()

    assert not at.exception
    # Redesign: passing shows a celebratory headline; score text still present.
    assert any("Passed" in h.value for h in at.header)
    markdown_blob = " ".join(m.value for m in at.markdown)
    assert "85%" in markdown_blob


def test_quiz_page_renders_topic_and_difficulty_chips(monkeypatch):
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()
    _click(at, "Start quiz")
    assert not at.exception
    assert at.session_state["view"] == "quiz"

    # Redesign: the question card header carries text-labelled chips. Chip text is
    # emitted as HTML via st.markdown, so it shows up in the markdown blob.
    markdown_blob = " ".join(m.value for m in at.markdown)
    assert "conceptual" in markdown_blob      # difficulty chip
    assert "Question 1 of 20" in markdown_blob  # counter chip


def test_quiz_countdown_renders_when_timer_enabled(monkeypatch):
    """With a backend-enabled timer, the quiz header shows the live countdown pill."""
    monkeypatch.setattr(service_module, "QuizService", _FakeTimerService)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()
    _click(at, "Start quiz")
    assert not at.exception
    assert at.session_state["view"] == "quiz"
    # The countdown text is emitted as HTML via st.markdown by the fragment.
    markdown_blob = " ".join(m.value for m in at.markdown)
    assert "remaining" in markdown_blob
    assert "⏱" in markdown_blob


def test_quiz_countdown_absent_when_timer_disabled(monkeypatch):
    """Without a timer block (the default), no countdown text renders on the quiz."""
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT).run()
    _click(at, "Start quiz")
    assert not at.exception
    assert at.session_state["view"] == "quiz"
    markdown_blob = " ".join(m.value for m in at.markdown)
    assert "remaining" not in markdown_blob
    assert "⏱" not in markdown_blob


def test_history_view_empty_state(monkeypatch):
    monkeypatch.setattr(service_module, "QuizService", _FakeService)
    at = AppTest.from_file(_APP, default_timeout=_TIMEOUT)
    at.session_state["view"] = "history"
    at.run()
    assert not at.exception
    assert any("No attempts yet" in i.value for i in at.info)
