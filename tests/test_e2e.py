"""End-to-end tests that drive the COMPILED graph, fully offline.

Every external seam is mocked so the whole product runs without network or API
keys:

- ``src.llm.generate_structured`` — returns a valid 20-question ``QuizSet`` whose
  per-topic counts are read straight out of the allocation plan embedded in the
  prompt (so it satisfies ``generate_quiz``'s validator for ANY plan, fresh or
  gap-biased), plus canned ``SearchQueries`` / ``RankedPicks`` for the two search
  nodes (the picks' gap topic is likewise parsed from the prompt so they stay
  valid whichever topic turns out to be the gap).
- ``src.llm.generate_text`` — a canned gap-summary string.
- ``src.search_clients.youtube_search`` / ``article_search`` — canned candidate
  results, with call counters so a scenario can assert they never ran.
- ``src.nodes.administer_test.input_fn`` — scripted answers (a/b/c/d letters).

The quiz's random shuffle is stubbed to identity so question order matches the
allocation plan (topic ``a`` block, then topic ``b`` block), which lets us script
answers that yield an exact, deterministic score. ``topics.yaml`` and ``attempts/``
live in ``tmp_path`` via ``monkeypatch.chdir`` — the nodes resolve those relative
paths from the cwd, so no source change is needed to redirect them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from src import llm, search_clients
from src.graph import build_graph
from src.models import (
    MCQQuestion,
    QuizSet,
    RankedPick,
    RankedPicks,
    SearchQueries,
    SearchQuery,
)
from src.nodes import administer_test

# --- fixture config -------------------------------------------------------

# retake_gap_bias is deliberately 0.60 (not the repo's 0.40): with exactly two
# enabled topics and one gap, reserving 60% of the questions for the gap makes
# the retake bias observable — the old gap topic ends up with MORE questions
# (12) than the other topic (8), so "biased toward the old gaps" is literally
# true and easy to assert.
_TOPICS_YAML = """\
quiz:
  num_questions: 20
  pass_threshold: 0.70
  gap_topic_threshold: 0.60
  retake_gap_bias: 0.60
  num_videos: 3
  num_articles: 3

topics:
  - {id: a, name: "Topic A", completed: true}
  - {id: b, name: "Topic B", completed: true}
  - {id: c, name: "Topic C (disabled)", completed: false}
"""

# Matches an allocation line like ``a  |  Topic A  |  10 question(s)``.
_ALLOC_RE = re.compile(r"^(\S+)\s+\|.*\|\s+(\d+)\s+question", re.M)
# Matches a gap line like ``- b | Topic B``.
_GAP_RE = re.compile(r"^-\s+(\S+)\s+\|", re.M)
# Matches a candidate line like ``url: https://youtu.be/v0``.
_URL_RE = re.compile(r"url:\s+(\S+)")


def _plan_counts(quiz_prompt: str) -> dict[str, int]:
    """Extract the per-topic allocation ``{topic_id: count}`` from a quiz prompt."""
    return {tid: int(n) for tid, n in _ALLOC_RE.findall(quiz_prompt)}


class _Harness:
    """Holds all mock state and prompt/call recordings for one graph run."""

    def __init__(self) -> None:
        self.prompts: list[tuple[str, str]] = []  # (schema_name, prompt)
        self.calls = {"youtube": 0, "articles": 0}
        self._answers = iter(())

    # -- input seam --------------------------------------------------------
    def set_answers(self, answers: list[str]) -> None:
        self._answers = iter(answers)

    def input_fn(self, _prompt: str = "") -> str:
        return next(self._answers)

    # -- llm seam ----------------------------------------------------------
    def generate_structured(self, prompt: str, schema):
        self.prompts.append((schema.__name__, prompt))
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

    # -- search seams ------------------------------------------------------
    def youtube_search(self, _query: str, _max_results: int = 5) -> list[dict]:
        self.calls["youtube"] += 1
        return [
            {
                "title": f"Video {i}",
                "url": f"https://youtu.be/v{i}",
                "channel": "Chan",
                "published_at": "2025-01-01T00:00:00Z",
            }
            for i in range(4)  # 4 candidates -> ranker keeps the top 3
        ]

    def article_search(self, _query: str, _max_results: int = 5) -> list[dict]:
        self.calls["articles"] += 1
        return [
            {"title": f"Article {i}", "url": f"https://ex.com/a{i}", "snippet": "..."}
            for i in range(4)
        ]

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _first_gap(prompt: str) -> str:
        match = _GAP_RE.search(prompt)
        assert match, f"no gap topic found in prompt:\n{prompt}"
        return match.group(1)

    @staticmethod
    def _build_quizset(prompt: str) -> QuizSet:
        """Build a QuizSet honoring the exact per-topic counts in the prompt.

        Every question's correct answer is option A (index 0), and the questions
        are emitted topic-by-topic in the plan's order, so a caller with the
        shuffle stubbed knows precisely which question sits at which position.
        """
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
    monkeypatch.setattr(administer_test, "input_fn", harness.input_fn)
    # Keep question order == plan order so scripted answers hit known positions.
    monkeypatch.setattr("src.nodes.generate_quiz.random.shuffle", lambda seq: None)
    return harness


# Correct answer is always option A. "a" == correct, "b" == wrong.
def _answers(a_correct: int, a_total: int, b_correct: int, b_total: int) -> list[str]:
    """Scripted letters: topic-a block first, then topic-b block (plan order)."""
    a_block = ["a"] * a_correct + ["b"] * (a_total - a_correct)
    b_block = ["a"] * b_correct + ["b"] * (b_total - b_correct)
    return a_block + b_block


def _quiz_prompts(harness: _Harness) -> list[str]:
    return [p for name, p in harness.prompts if name == "QuizSet"]


# --- Scenario A: FAIL path ------------------------------------------------


def test_scenario_a_fail_path(tmp_path, monkeypatch):
    harness = _install(monkeypatch, tmp_path)
    # Fresh run -> even 10/10 plan. a: 8/10 correct (0.8), b: 3/10 correct (0.3).
    # Total 11/20 = 55%.
    harness.set_answers(_answers(a_correct=8, a_total=10, b_correct=3, b_total=10))

    final = build_graph().invoke({"recommendations": []})

    # Failed, and topic "b" is the (only) gap, ranked first.
    assert final["passed"] is False
    assert abs(final["score"] - 0.55) < 1e-9
    assert final["gap_topics"][0] == "b"
    assert "b" in final["gap_topics"]
    assert "a" not in final["gap_topics"]  # 0.8 is above the 0.60 gap threshold

    # Exactly 3 videos + 3 articles, every gap_topic_id valid.
    recs = final["recommendations"]
    videos = [r for r in recs if r["kind"] == "video"]
    articles = [r for r in recs if r["kind"] == "article"]
    assert len(videos) == 3
    assert len(articles) == 3
    assert all(r["gap_topic_id"] in final["gap_topics"] for r in recs)

    # attempt_1.json exists and its contents match the run.
    saved = json.loads(
        (tmp_path / "attempts" / "attempt_1.json").read_text(encoding="utf-8")
    )
    assert saved["attempt_number"] == 1
    assert saved["passed"] is False
    assert abs(saved["score"] - 0.55) < 1e-9
    assert saved["gap_topics"] == ["b"]
    assert saved["per_topic_accuracy"]["a"] == 0.8
    assert saved["per_topic_accuracy"]["b"] == 0.3
    assert len(saved["recommendations"]) == 6
    # 9 wrong answers were recorded (2 on topic a + 7 on topic b).
    assert len(saved["wrong_questions"]) == 9


# --- Scenario B: PASS path ------------------------------------------------


def test_scenario_b_pass_path(tmp_path, monkeypatch):
    harness = _install(monkeypatch, tmp_path)
    # a: 9/10, b: 8/10 -> 17/20 = 85%, above the 70% pass threshold.
    harness.set_answers(_answers(a_correct=9, a_total=10, b_correct=8, b_total=10))

    final = build_graph().invoke({"recommendations": []})

    assert final["passed"] is True
    assert abs(final["score"] - 0.85) < 1e-9

    # Recommendations stay empty and the search nodes never ran.
    assert final.get("recommendations") == []
    assert final.get("gap_topics") is None or final.get("gap_topics") == []
    assert harness.calls == {"youtube": 0, "articles": 0}

    # The attempt file is still written on the pass branch.
    saved = json.loads(
        (tmp_path / "attempts" / "attempt_1.json").read_text(encoding="utf-8")
    )
    assert saved["attempt_number"] == 1
    assert saved["passed"] is True
    assert saved["recommendations"] == []
    assert saved["gap_topics"] == []


# --- Scenario C: RETAKE loop ----------------------------------------------


def test_scenario_c_retake_loop(tmp_path, monkeypatch):
    harness = _install(monkeypatch, tmp_path)

    # First attempt: identical to Scenario A -> fail, gap "b", attempt_1.json.
    harness.set_answers(_answers(a_correct=8, a_total=10, b_correct=3, b_total=10))
    first = build_graph().invoke({"recommendations": []})
    assert first["gap_topics"] == ["b"]
    first_quiz_prompt = _quiz_prompts(harness)[0]
    assert _plan_counts(first_quiz_prompt) == {"a": 10, "b": 10}  # even, fresh run

    # Second attempt in the SAME tmp dirs. Retake plan biases toward the old gap
    # "b" (12 questions) so the plan order is now a-block(8) then b-block(12).
    # This run: a weak (2/8), b strong (10/12) -> 12/20 = 60%, still failing, and
    # the NEW gap is "a" (distinct from the biasing gap "b").
    harness.set_answers(_answers(a_correct=2, a_total=8, b_correct=10, b_total=12))
    second = build_graph().invoke({"recommendations": []})

    # attempt_number advanced and the previous gaps were loaded from attempt_1.
    assert second["attempt_number"] == 2
    assert second["previous_gaps"] == ["b"]

    # The retake generate call received a plan biased toward the old gap "b".
    retake_quiz_prompt = _quiz_prompts(harness)[1]
    retake_counts = _plan_counts(retake_quiz_prompt)
    assert retake_counts == {"a": 8, "b": 12}
    assert retake_counts["b"] == round(20 * 0.60)  # gap block == retake_gap_bias
    assert retake_counts["b"] > retake_counts["a"]  # biased toward the old gap

    # New run produced NEW gaps and NEW recommendations, all persisted.
    assert second["passed"] is False
    assert second["gap_topics"] == ["a"]
    new_recs = second["recommendations"]
    assert len([r for r in new_recs if r["kind"] == "video"]) == 3
    assert len([r for r in new_recs if r["kind"] == "article"]) == 3
    assert all(r["gap_topic_id"] == "a" for r in new_recs)

    saved2 = json.loads(
        (tmp_path / "attempts" / "attempt_2.json").read_text(encoding="utf-8")
    )
    assert saved2["attempt_number"] == 2
    assert saved2["gap_topics"] == ["a"]
    assert len(saved2["recommendations"]) == 6
    assert all(r["gap_topic_id"] == "a" for r in saved2["recommendations"])
