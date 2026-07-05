"""Offline tests for the QuizService facade (src/service.py).

Every external seam is mocked exactly as in the phase-1 / e2e tests — no network,
no API keys:

- ``src.llm.generate_structured`` — a valid 20-question ``QuizSet`` whose per-topic
  counts are read from the allocation plan in the prompt, plus canned
  ``SearchQueries`` / ``RankedPicks`` for the two search nodes.
- ``src.llm.generate_text`` — a canned gap-summary string.
- ``src.search_clients.youtube_search`` / ``article_search`` — canned candidates
  with call counters so a scenario can assert they never ran.

The quiz shuffle is stubbed to identity so question order matches the plan (topic
``a`` block then topic ``b`` block), letting us script answers that yield an exact,
deterministic score. ``topics.yaml`` and ``attempts/`` live under ``tmp_path`` via
``monkeypatch.chdir``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src import llm, search_clients
from src.models import (
    MCQQuestion,
    QuizSet,
    RankedPick,
    RankedPicks,
    SearchQueries,
    SearchQuery,
)
from src.service import QuizService

# Two enabled topics, gap threshold 0.60 — mirrors the e2e fixture.
_TOPICS_YAML = """\
quiz:
  num_questions: 20
  pass_threshold: 0.70
  gap_topic_threshold: 0.60
  retake_gap_bias: 0.40
  num_videos: 3
  num_articles: 3

topics:
  - {id: a, name: "Topic A", completed: true}
  - {id: b, name: "Topic B", completed: true}
  - {id: c, name: "Topic C (disabled)", completed: false}
"""

_ALLOC_RE = re.compile(r"^(\S+)\s+\|.*\|\s+(\d+)\s+question", re.M)
_GAP_RE = re.compile(r"^-\s+(\S+)\s+\|", re.M)
_URL_RE = re.compile(r"url:\s+(\S+)")


class _Harness:
    """Holds mock state and call counters for one service scenario."""

    def __init__(self) -> None:
        self.calls = {"youtube": 0, "articles": 0}

    def generate_structured(self, prompt: str, schema):
        if schema is QuizSet:
            return self._build_quizset(prompt)
        if schema is SearchQueries:
            gap = self._first_gap(prompt)
            return SearchQueries(queries=[SearchQuery(gap_topic_id=gap, query="q")])
        if schema is RankedPicks:
            gap = self._first_gap(prompt)
            urls = _URL_RE.findall(prompt)
            return RankedPicks(
                picks=[RankedPick(url=u, gap_topic_id=gap, why="why") for u in urls]
            )
        raise AssertionError(f"unexpected schema {schema!r}")

    @staticmethod
    def generate_text(_prompt: str) -> str:
        return "The learner confuses the core concepts of the weak topic."

    def youtube_search(self, _query: str, _max_results: int = 5) -> list[dict]:
        self.calls["youtube"] += 1
        return [
            {"title": f"Video {i}", "url": f"https://youtu.be/v{i}", "channel": "Chan"}
            for i in range(4)
        ]

    def article_search(self, _query: str, _max_results: int = 5) -> list[dict]:
        self.calls["articles"] += 1
        return [
            {"title": f"Article {i}", "url": f"https://ex.com/a{i}", "snippet": "..."}
            for i in range(4)
        ]

    @staticmethod
    def _first_gap(prompt: str) -> str:
        match = _GAP_RE.search(prompt)
        assert match, f"no gap topic found in prompt:\n{prompt}"
        return match.group(1)

    @staticmethod
    def _build_quizset(prompt: str) -> QuizSet:
        """QuizSet honoring the per-topic counts in the prompt; answer is A (0)."""
        questions: list[MCQQuestion] = []
        for tid, count in _ALLOC_RE.findall(prompt):
            for _ in range(int(count)):
                questions.append(
                    MCQQuestion(
                        topic_id=tid,
                        difficulty="conceptual",
                        question=f"Question about {tid}",
                        options=["correct", "wrong1", "wrong2", "wrong3"],
                        correct_index=0,
                        explanation="Because the docs say so.",
                    )
                )
        return QuizSet(questions=questions)


def _install(monkeypatch, tmp_path: Path) -> _Harness:
    """Write topics.yaml into tmp_path, chdir there, and wire every mock seam."""
    (tmp_path / "topics.yaml").write_text(_TOPICS_YAML, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    harness = _Harness()
    monkeypatch.setattr(llm, "generate_structured", harness.generate_structured)
    monkeypatch.setattr(llm, "generate_text", harness.generate_text)
    monkeypatch.setattr(search_clients, "youtube_search", harness.youtube_search)
    monkeypatch.setattr(search_clients, "article_search", harness.article_search)
    # Keep question order == plan order (a-block then b-block) for scripted scores.
    monkeypatch.setattr("src.nodes.generate_quiz.random.shuffle", lambda seq: None)
    return harness


# 11 correct (index 0), 9 wrong -> 55%. Topic a (0-9) all correct, topic b
# (10-19) only position 10 correct -> b accuracy 0.1, the single gap.
_FAIL_ANSWERS = [0] * 11 + [1] * 9
# 17 correct -> 85%, above the 70% pass threshold.
_PASS_ANSWERS = [0] * 17 + [1] * 3
# 12 correct: 6/10 in EACH topic block -> both topics exactly at the 0.60 gap
# threshold, overall 0.60 < 0.70 -> FAIL with NO below-threshold topic. This is
# the exact bug scenario: strict rule finds nothing, the fallback must fill it.
_THRESHOLD_ANSWERS = [0] * 6 + [1] * 4 + [0] * 6 + [1] * 4


def test_start_quiz_returns_20_questions_stripped_of_answers(tmp_path, monkeypatch):
    _install(monkeypatch, tmp_path)
    result = QuizService().start_quiz()

    assert len(result["questions"]) == 20
    for q in result["questions"]:
        assert "correct_index" not in q
        assert "explanation" not in q
        # The visible fields a UI needs survive.
        assert q["options"] and q["question"] and q["topic_id"]

    assert result["attempt_number"] == 1
    assert [t["id"] for t in result["enabled_topics"]] == ["a", "b"]
    assert result["previous_gaps"] == []
    assert isinstance(result["session_id"], str) and result["session_id"]


def test_submit_wrong_length_raises_value_error(tmp_path, monkeypatch):
    _install(monkeypatch, tmp_path)
    service = QuizService()
    start = service.start_quiz()

    with pytest.raises(ValueError):
        service.submit_answers(start["session_id"], [0, 1, 2])  # too short


def test_failing_submission_returns_recs_and_writes_attempt(tmp_path, monkeypatch):
    harness = _install(monkeypatch, tmp_path)
    service = QuizService()
    start = service.start_quiz()

    result = service.submit_answers(start["session_id"], _FAIL_ANSWERS)

    assert result["passed"] is False
    assert abs(result["score"] - 0.55) < 1e-9
    assert result["gap_topics"] == ["b"]

    videos = [r for r in result["recommendations"] if r["kind"] == "video"]
    articles = [r for r in result["recommendations"] if r["kind"] == "article"]
    assert len(videos) == 3
    assert len(articles) == 3
    assert harness.calls == {"youtube": 1, "articles": 1}

    # wrong_questions now carry the correct answer text AND the explanation.
    assert len(result["wrong_questions"]) == 9
    for wq in result["wrong_questions"]:
        assert wq["correct_answer"] == "correct"
        assert wq["explanation"] == "Because the docs say so."

    saved = json.loads(
        (tmp_path / "attempts" / "attempt_1.json").read_text(encoding="utf-8")
    )
    assert saved["attempt_number"] == 1
    assert saved["passed"] is False
    assert abs(saved["score"] - 0.55) < 1e-9
    assert saved["gap_topics"] == ["b"]
    assert len(saved["recommendations"]) == 6


def test_failed_at_threshold_still_yields_gaps_and_recs(tmp_path, monkeypatch):
    """Regression for the empty-recommendations bug.

    Both topics land exactly at the 0.60 gap threshold (not below it) yet the
    attempt fails overall — previously this produced empty gap_topics and bare
    "Recommended videos/articles" headers. The fallback must now surface the two
    weakest topics and the searches must return the full 3 + 3.
    """
    harness = _install(monkeypatch, tmp_path)
    service = QuizService()
    start = service.start_quiz()

    result = service.submit_answers(start["session_id"], _THRESHOLD_ANSWERS)

    assert result["passed"] is False
    assert abs(result["score"] - 0.60) < 1e-9
    # No topic is below the gap threshold, so the fallback fills the two weakest.
    assert result["gap_topics"] == ["a", "b"]

    videos = [r for r in result["recommendations"] if r["kind"] == "video"]
    articles = [r for r in result["recommendations"] if r["kind"] == "article"]
    assert len(videos) == 3
    assert len(articles) == 3
    assert result["search_errors"] == []


def test_youtube_failure_isolated_articles_still_returned(tmp_path, monkeypatch):
    """A YouTube outage empties videos + records an error but never sinks articles."""
    harness = _install(monkeypatch, tmp_path)

    def boom(_query, _max_results=5):
        raise RuntimeError("Missing required environment variable YOUTUBE_API_KEY.")

    monkeypatch.setattr(search_clients, "youtube_search", boom)

    service = QuizService()
    start = service.start_quiz()
    result = service.submit_answers(start["session_id"], _FAIL_ANSWERS)

    videos = [r for r in result["recommendations"] if r["kind"] == "video"]
    articles = [r for r in result["recommendations"] if r["kind"] == "article"]
    assert videos == []          # the failed backend contributes nothing...
    assert len(articles) == 3    # ...but the independent article search is intact.

    assert len(result["search_errors"]) == 1
    err = result["search_errors"][0]
    assert err["kind"] == "video" and err["source"] == "youtube"
    assert "YOUTUBE_API_KEY" in err["message"]
    # The article backend was still hit exactly once.
    assert harness.calls["articles"] == 1


def test_passing_submission_no_recs_and_search_not_called(tmp_path, monkeypatch):
    harness = _install(monkeypatch, tmp_path)
    service = QuizService()
    start = service.start_quiz()

    result = service.submit_answers(start["session_id"], _PASS_ANSWERS)

    assert result["passed"] is True
    assert abs(result["score"] - 0.85) < 1e-9
    assert result["recommendations"] == []
    assert result["gap_topics"] == []
    assert harness.calls == {"youtube": 0, "articles": 0}

    saved = json.loads(
        (tmp_path / "attempts" / "attempt_1.json").read_text(encoding="utf-8")
    )
    assert saved["passed"] is True
    assert saved["recommendations"] == []


def test_two_sequential_sessions_increment_attempt_number(tmp_path, monkeypatch):
    _install(monkeypatch, tmp_path)
    service = QuizService()

    first = service.start_quiz()
    assert first["attempt_number"] == 1
    service.submit_answers(first["session_id"], _FAIL_ANSWERS)

    second = service.start_quiz()
    assert second["attempt_number"] == 2
    # The just-saved attempt's gap ("b") is pulled forward for the retake.
    assert second["previous_gaps"] == ["b"]
    result2 = service.submit_answers(second["session_id"], _FAIL_ANSWERS)
    assert result2["attempt_number"] == 2

    assert (tmp_path / "attempts" / "attempt_1.json").is_file()
    assert (tmp_path / "attempts" / "attempt_2.json").is_file()


def test_unknown_session_id_raises_key_error(tmp_path, monkeypatch):
    _install(monkeypatch, tmp_path)
    with pytest.raises(KeyError):
        QuizService().submit_answers("does-not-exist", [0] * 20)
