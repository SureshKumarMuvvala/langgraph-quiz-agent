"""Phase-2 final verification — end-to-end, fully offline (mock LLM + search).

These four scenarios prove the phase-2 additions (the ``QuizService`` facade, the
provider abstraction, and the Streamlit UI) hang together correctly WITHOUT ever
touching the network or needing an API key:

- **A — provider parity:** the same service flow run once forced to ``anthropic``
  and once to ``openai`` yields an identical result STRUCTURE, and each run
  instantiates only the correct provider's chat class. Here we patch the provider
  CLASSES (``ChatAnthropic`` / ``ChatOpenAI``) rather than the ``generate_*``
  seams, so the real ``get_llm`` runs and we can observe which class it built.
- **B — UI-to-service integration:** ``streamlit.testing.v1.AppTest`` drives the
  REAL ``QuizService`` (only ``src.llm`` and ``src.search_clients`` — the external
  boundaries — are mocked). We click through Start → answer all 20 (~55%) →
  Submit and assert the results screen and the persisted attempt file.
- **C — provider misconfiguration:** with the selected provider's key missing the
  service raises the friendly ``RuntimeError``; the UI surfaces it as an
  ``st.error`` naming the env var and writes no attempt file.
- **D — regression:** the original phase-1 CLI graph e2e tests are imported and
  re-run here so this file fails loudly if that path regressed. They were NOT
  modified during phase 2 (see the note on the import below).

The mock harness mirrors the phase-1 ``tests/test_e2e.py`` and
``tests/test_service.py`` fixtures exactly: a ``QuizSet`` whose per-topic counts
are parsed out of the allocation plan embedded in the prompt (so it satisfies
``generate_quiz``'s validator for any plan), canned ``SearchQueries`` /
``RankedPicks`` whose gap topic is likewise read from the prompt, a canned
gap-summary string, and canned search candidates. The quiz shuffle is stubbed to
identity so question order matches the plan (topic ``a`` block then ``b`` block),
which lets us script an exact, deterministic 55% score.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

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

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = str(REPO_ROOT / "app.py")

# Chart-heavy Streamlit views pull in Altair/pyarrow on first render, which can
# exceed AppTest's stingy 3s default; give every run generous headroom.
_TIMEOUT = 30

# Two enabled topics, gap threshold 0.60 — mirrors the phase-1 fixtures.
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

# Regexes shared with the phase-1 harness: pull the per-topic allocation, the
# first gap topic, and the candidate urls straight out of a prompt.
_ALLOC_RE = re.compile(r"^(\S+)\s+\|.*\|\s+(\d+)\s+question", re.M)
_GAP_RE = re.compile(r"^-\s+(\S+)\s+\|", re.M)
_URL_RE = re.compile(r"url:\s+(\S+)")

_GAP_SUMMARY = "The learner confuses the core concepts of the weak topic."

# 11 correct (option index 0) then 9 wrong -> 55%. With the shuffle stubbed the
# plan order is topic-a block (0-9) then topic-b block (10-19), so topic a is all
# correct and topic b is 1/10 -> b is the single gap. Same script as phase-1.
_FAIL_ANSWERS = [0] * 11 + [1] * 9


# --------------------------------------------------------------------------- #
# Shared mock builders (identical semantics to the phase-1 harness)
# --------------------------------------------------------------------------- #
def _first_gap(prompt: str) -> str:
    match = _GAP_RE.search(prompt)
    assert match, f"no gap topic found in prompt:\n{prompt}"
    return match.group(1)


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


def _build_structured(prompt: str, schema):
    """Canned structured output for any schema the nodes ask for.

    Argument order mirrors the real ``llm.generate_structured(prompt, schema)`` so
    this can be monkeypatched straight in as that seam.
    """
    if schema is QuizSet:
        return _build_quizset(prompt)
    if schema is SearchQueries:
        gap = _first_gap(prompt)
        return SearchQueries(queries=[SearchQuery(gap_topic_id=gap, query="q")])
    if schema is RankedPicks:
        gap = _first_gap(prompt)
        urls = _URL_RE.findall(prompt)
        return RankedPicks(
            picks=[RankedPick(url=u, gap_topic_id=gap, why="why") for u in urls]
        )
    raise AssertionError(f"unexpected schema {schema!r}")


def _fake_youtube(_query: str, _max_results: int = 5) -> list[dict]:
    return [
        {"title": f"Video {i}", "url": f"https://youtu.be/v{i}", "channel": "Chan"}
        for i in range(4)  # 4 candidates -> ranker keeps the top 3
    ]


def _fake_articles(_query: str, _max_results: int = 5) -> list[dict]:
    return [
        {"title": f"Article {i}", "url": f"https://ex.com/a{i}", "snippet": "..."}
        for i in range(4)
    ]


def _prep_repo(dir_path: Path, monkeypatch) -> None:
    """Write topics.yaml into `dir_path`, chdir there, and stub the quiz shuffle.

    Leaves topics.yaml and the attempts/ dir under `dir_path` so nothing touches
    the real repo, and keeps question order == plan order for scripted scores.
    """
    dir_path.mkdir(parents=True, exist_ok=True)
    (dir_path / "topics.yaml").write_text(_TOPICS_YAML, encoding="utf-8")
    monkeypatch.chdir(dir_path)
    monkeypatch.setattr("src.nodes.generate_quiz.random.shuffle", lambda seq: None)


def _patch_search(monkeypatch) -> None:
    monkeypatch.setattr(search_clients, "youtube_search", _fake_youtube)
    monkeypatch.setattr(search_clients, "article_search", _fake_articles)


def _patch_llm_seams(monkeypatch) -> None:
    """Patch the generate_* seams directly (nodes never reach get_llm)."""
    monkeypatch.setattr(llm, "generate_structured", _build_structured)
    monkeypatch.setattr(llm, "generate_text", lambda _prompt: _GAP_SUMMARY)


@pytest.fixture(autouse=True)
def _reset_provider():
    """Clear any provider override before and after each test."""
    llm.set_provider(None)
    yield
    llm.set_provider(None)


# --------------------------------------------------------------------------- #
# Scenario A — provider parity
# --------------------------------------------------------------------------- #
class _FakeStructured:
    """Stand-in for `llm.with_structured_output(schema)`."""

    def __init__(self, schema) -> None:
        self._schema = schema

    def invoke(self, prompt: str):
        return _build_structured(prompt, self._schema)


class _FakeChat:
    """A chat model whose structured + text calls return canned data offline."""

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs

    def with_structured_output(self, schema):
        return _FakeStructured(schema)

    def invoke(self, prompt: str):
        # generate_text reads `.content`; a plain string is the common case.
        return SimpleNamespace(content=_GAP_SUMMARY)


def _recording_factory(provider: str, record: list[str]):
    """Return a ChatAnthropic/ChatOpenAI stand-in that logs each instantiation."""

    def factory(**kwargs):
        record.append(provider)
        return _FakeChat(**kwargs)

    return factory


def _run_flow_with_provider(dir_path: Path, provider: str, monkeypatch):
    """Run start_quiz + a failing submit under `provider`, patching the classes.

    Returns (start_payload, result, instantiation_record). The real get_llm runs;
    only ChatAnthropic/ChatOpenAI are swapped for recording fakes, so the record
    tells us exactly which provider class was constructed.
    """
    _prep_repo(dir_path, monkeypatch)
    _patch_search(monkeypatch)
    # Real get_llm must not read a real .env; both keys are present so the key
    # check passes for whichever provider is selected.
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-anthropic")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")

    record: list[str] = []
    monkeypatch.setattr(llm, "ChatAnthropic", _recording_factory("anthropic", record))
    monkeypatch.setattr(llm, "ChatOpenAI", _recording_factory("openai", record))

    service = QuizService()
    start = service.start_quiz(provider)
    result = service.submit_answers(start["session_id"], _FAIL_ANSWERS)
    return start, result, record


def test_scenario_a_provider_parity(tmp_path, monkeypatch):
    a_start, a_result, a_record = _run_flow_with_provider(
        tmp_path / "anthropic", "anthropic", monkeypatch
    )
    b_start, b_result, b_record = _run_flow_with_provider(
        tmp_path / "openai", "openai", monkeypatch
    )

    # Each run instantiated ONLY its own provider's class — never the other's.
    assert a_record and all(p == "anthropic" for p in a_record)
    assert "openai" not in a_record
    assert b_record and all(p == "openai" for p in b_record)
    assert "anthropic" not in b_record

    # Identical start-payload STRUCTURE and a full 20-question quiz both times.
    assert a_start.keys() == b_start.keys()
    assert len(a_start["questions"]) == len(b_start["questions"]) == 20

    # Identical result STRUCTURE: same keys, same failing shape, 3 videos + 3
    # articles regardless of which provider answered.
    assert a_result.keys() == b_result.keys()
    for result in (a_result, b_result):
        assert result["passed"] is False
        assert abs(result["score"] - 0.55) < 1e-9
        videos = [r for r in result["recommendations"] if r["kind"] == "video"]
        articles = [r for r in result["recommendations"] if r["kind"] == "article"]
        assert len(videos) == 3
        assert len(articles) == 3


# --------------------------------------------------------------------------- #
# Scenario B — UI-to-service integration (real QuizService, mocked boundaries)
# --------------------------------------------------------------------------- #
def _click(at: AppTest, label: str) -> None:
    """Click the first button whose label matches, then rerun the app."""
    for button in at.button:
        if button.label == label:
            button.click().run()
            return
    raise AssertionError(
        f"button {label!r} not found; have {[b.label for b in at.button]}"
    )


def _seed_quiz_view(at: AppTest, service: QuizService, start: dict, answers: dict) -> None:
    """Put a fresh AppTest straight into the QUIZ view backed by a REAL session.

    We inject the live ``QuizService`` (holding the started session) and the
    accumulated ``answers`` map, exactly as the running app would have them, then
    render. This side-steps an AppTest quirk: the keyless Home provider radio is
    retained in the element tree across reruns and becomes unreadable once we
    leave Home, which crashes ``get_widget_states`` on any later rerun. Starting
    directly in the quiz view (never rendering Home) avoids retaining that widget,
    so we can click Submit and reach Results. The submit itself still flows
    through the REAL ``QuizService.submit_answers``.
    """
    at.session_state["service"] = service
    at.session_state["view"] = "quiz"
    at.session_state["session_id"] = start["session_id"]
    at.session_state["questions"] = start["questions"]
    at.session_state["answers"] = answers
    at.session_state["q_index"] = 0
    at.session_state["start_meta"] = {
        "attempt_number": start["attempt_number"],
        "enabled_topics": start["enabled_topics"],
        "previous_gaps": start["previous_gaps"],
    }


def test_scenario_b_ui_to_service_integration(tmp_path, monkeypatch):
    _prep_repo(tmp_path, monkeypatch)
    _patch_search(monkeypatch)
    _patch_llm_seams(monkeypatch)

    # --- Phase 1: the UI's Start button drives the REAL start_quiz -------------
    at = AppTest.from_file(APP_PATH, default_timeout=_TIMEOUT).run()
    assert not at.exception
    _click(at, "Start quiz")
    assert at.session_state["view"] == "quiz"
    assert len(at.session_state["questions"]) == 20
    # The live service now holds the started session in memory.
    service: QuizService = at.session_state["service"]
    start = {
        "session_id": at.session_state["session_id"],
        "attempt_number": at.session_state["start_meta"]["attempt_number"],
        "questions": at.session_state["questions"],
        "enabled_topics": at.session_state["start_meta"]["enabled_topics"],
        "previous_gaps": at.session_state["start_meta"]["previous_gaps"],
    }

    # --- Phase 2: answer all 20, then the UI's Submit drives REAL submit -------
    # First 11 correct (option 0), the rest wrong (option 1) -> ~55%, topic b the
    # gap. The answers accumulate in the same session_state["answers"] map the
    # quiz screen fills as the user clicks through the questions.
    answers = {i: (0 if i < 11 else 1) for i in range(20)}
    at2 = AppTest.from_file(APP_PATH, default_timeout=_TIMEOUT)
    _seed_quiz_view(at2, service, start, answers)
    at2.run()
    assert not at2.exception
    _click(at2, "✅ Submit quiz")
    assert not at2.exception
    assert at2.session_state["view"] == "results"

    # Redesign: the score renders as a gauge + stat pill (not st.metric); the 55%
    # still shows as text in the pill's HTML. The fail headline reframes to the
    # study-plan message and a slim danger banner keeps the fail as an st.error.
    markdown_blob = " ".join(m.value for m in at2.markdown)
    assert "55%" in markdown_blob
    assert any("study plan" in h.value.lower() for h in at2.header)
    assert any("below the 70% pass mark" in e.value for e in at2.error)

    # Six recommendation links (3 videos + 3 articles) rendered on the fail path.
    subheaders = [s.value for s in at2.subheader]
    assert "🎬 Recommended videos" in subheaders
    assert "📄 Recommended articles" in subheaders
    video_links = re.findall(r"https://youtu\.be/v\d", markdown_blob)
    article_links = re.findall(r"https://ex\.com/a\d", markdown_blob)
    assert len(video_links) == 3
    assert len(article_links) == 3

    # The attempt was persisted to the tmp attempts dir by the real save node.
    attempt = tmp_path / "attempts" / "attempt_1.json"
    assert attempt.is_file()
    saved = json.loads(attempt.read_text(encoding="utf-8"))
    assert saved["passed"] is False
    assert abs(saved["score"] - 0.55) < 1e-9
    assert saved["gap_topics"] == ["b"]
    assert len(saved["recommendations"]) == 6


# --------------------------------------------------------------------------- #
# Scenario C — provider misconfiguration (selected key missing)
# --------------------------------------------------------------------------- #
def _unset_keys(monkeypatch) -> None:
    """Make get_llm's key check fail for real by clearing env + .env loading."""
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)


def test_scenario_c_service_raises_friendly_error(tmp_path, monkeypatch):
    _prep_repo(tmp_path, monkeypatch)
    _patch_search(monkeypatch)
    _unset_keys(monkeypatch)
    # NOTE: the generate_* seams are deliberately NOT patched here so the real
    # get_llm runs and raises on the missing key.

    service = QuizService()
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY") as exc:
        service.start_quiz("anthropic")
    # The friendly error names ONLY the selected provider's var.
    assert "OPENAI_API_KEY" not in str(exc.value)

    # Nothing was graded or saved.
    assert not (tmp_path / "attempts").exists()


def test_scenario_c_ui_shows_friendly_error(tmp_path, monkeypatch):
    _prep_repo(tmp_path, monkeypatch)
    _patch_search(monkeypatch)
    _unset_keys(monkeypatch)

    at = AppTest.from_file(APP_PATH, default_timeout=_TIMEOUT).run()
    assert not at.exception  # home renders fine; the failure is only on Start

    _click(at, "Start quiz")

    # The missing-key RuntimeError surfaced as a friendly st.error naming the var.
    assert not at.exception
    assert any("ANTHROPIC_API_KEY" in e.value for e in at.error)
    # The app stayed on the start screen and wrote no attempt file.
    assert at.session_state["view"] == "start"
    assert not (tmp_path / "attempts").exists()


# --------------------------------------------------------------------------- #
# Scenario D — regression: the phase-1 CLI graph e2e path still passes untouched
# --------------------------------------------------------------------------- #
# We do not re-implement the phase-1 graph scenarios; we import and re-run them
# verbatim so this verification file fails if that path regressed. The phase-1
# tests were NOT modified during phase 2 (git blame on tests/test_e2e.py shows
# only the phase-1 "starter"/phase-1 commits), so importing them here re-asserts
# the ORIGINAL behavior rather than a weakened copy.
from tests.test_e2e import (  # noqa: E402
    test_scenario_a_fail_path as test_phase1_cli_fail_path,
    test_scenario_b_pass_path as test_phase1_cli_pass_path,
    test_scenario_c_retake_loop as test_phase1_cli_retake_loop,
)

__all__ = [
    "test_phase1_cli_fail_path",
    "test_phase1_cli_pass_path",
    "test_phase1_cli_retake_loop",
]
