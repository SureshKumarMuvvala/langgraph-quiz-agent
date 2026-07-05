"""Pure, testable helpers for the Streamlit UI (app.py).

app.py stays a thin rendering shell; anything with real logic — completion
counting, question code-block splitting, recommendation grouping, per-topic
accuracy rows, history table shaping, error friendliness — lives here so it can
be unit-tested without spinning up Streamlit. Nothing in this module imports
streamlit or touches the network.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

# Below this many seconds remaining the countdown flips to warning styling.
COUNTDOWN_WARNING_SECONDS = 120

# Accuracy/score band cutoffs (fractions, 0-1). Mirror topics.yaml's pass and
# gap thresholds so the results gauge, bars, and chips all band identically:
# danger below the gap mark, warning between gap and pass, success at/above pass.
GAP_THRESHOLD = 0.60
# PASS_THRESHOLD is defined below alongside the other display constants.

# Human-readable model captions for the provider selector.
PROVIDER_CAPTIONS: dict[str, str] = {
    "anthropic": "Claude Sonnet 4.6",
    "openai": "GPT-4o mini",
}

# Pass mark, mirrored from topics.yaml's quiz.pass_threshold for display only
# (the service is the source of truth for the actual pass/fail decision).
PASS_THRESHOLD = 0.70

# Matches a ```fenced code block```; DOTALL so the body may span lines. The inner
# group drops an optional language hint on the opening fence's first line.
_FENCE_RE = re.compile(r"```[^\n]*\n?(.*?)```", re.DOTALL)


def completion_stats(config: dict) -> tuple[int, int]:
    """Return (completed_topics, total_topics) from a loaded topics.yaml config."""
    topics = config.get("topics") or []
    done = sum(1 for t in topics if t.get("completed") is True)
    return done, len(topics)


def topic_rows(config: dict) -> list[dict]:
    """Return every topic as {id, name, completed} for the progress panel."""
    return [
        {
            "id": t.get("id", ""),
            "name": t.get("name", ""),
            "completed": t.get("completed") is True,
        }
        for t in (config.get("topics") or [])
    ]


def topic_groups(config: dict) -> tuple[list[dict], list[dict]]:
    """Split topic rows into (completed, not_covered) for the Course-progress page.

    Preserves the topics.yaml order within each group; the UI renders the
    completed group first.
    """
    rows = topic_rows(config)
    completed = [r for r in rows if r["completed"]]
    not_covered = [r for r in rows if not r["completed"]]
    return completed, not_covered


def completed_topic_ids(config: dict) -> list[str]:
    """Return the ids of the completed topics — the ids the quiz will draw from."""
    return [r["id"] for r in topic_rows(config) if r["completed"]]


def progress_summary(config: dict) -> str:
    """One-line Home summary: completion count plus the enabled topic ids.

    e.g. "📚 2/18 topics completed — quiz will cover: overview, graph_api".
    """
    done, total = completion_stats(config)
    ids = completed_topic_ids(config)
    covers = ", ".join(ids) if ids else "none yet"
    return f"📚 {done}/{total} topics completed — quiz will cover: {covers}"


def completion_percent(config: dict) -> int:
    """Whole-number completion percentage (0 when there are no topics)."""
    done, total = completion_stats(config)
    return round(done / total * 100) if total else 0


def latest_score(attempts: list[dict]) -> float | None:
    """Return the most recent attempt's score (attempts are oldest-first), or None."""
    if not attempts:
        return None
    return float(attempts[-1].get("score", 0.0))


def split_code_segments(text: str) -> list[tuple[str, str]]:
    """Split question text into ordered ("text"|"code", content) segments.

    Fenced ```code``` blocks become ("code", body) segments (rendered via
    st.code); everything else is ("text", chunk) (rendered via st.markdown).
    Empty text yields a single empty text segment so callers always get output.
    """
    if not text:
        return [("text", "")]

    segments: list[tuple[str, str]] = []
    last = 0
    for match in _FENCE_RE.finditer(text):
        before = text[last : match.start()].strip("\n")
        if before:
            segments.append(("text", before))
        code = match.group(1).strip("\n")
        segments.append(("code", code))
        last = match.end()

    tail = text[last:].strip("\n")
    if tail:
        segments.append(("text", tail))

    return segments or [("text", text)]


def answered_count(answers: dict[int, int]) -> int:
    """How many questions have a recorded (non-None) answer."""
    return sum(1 for v in answers.values() if v is not None)


def all_answered(answers: dict[int, int], total: int) -> bool:
    """True once every one of `total` questions has a recorded answer."""
    return answered_count(answers) >= total > 0


def answers_to_list(answers: dict[int, int], total: int) -> list[int]:
    """Flatten the index->option answer map into the ordered list the service wants.

    Any unanswered slot defaults to 0; callers should gate submission on
    ``all_answered`` first, so in practice every slot is filled.
    """
    return [int(answers.get(i, 0) or 0) for i in range(total)]


def answers_to_option_list(answers: dict[int, int], total: int) -> list[int | None]:
    """Flatten the answer map preserving unanswered slots as ``None``.

    Unlike ``answers_to_list`` (which defaults blanks to option 0), this keeps a
    faithful record: a question the user never touched stays ``None`` so the
    service counts it wrong instead of crediting an accidental option 0. Used for
    both explicit "submit incomplete" and the timer's auto-submit.
    """
    result: list[int | None] = []
    for i in range(total):
        value = answers.get(i)
        result.append(int(value) if value is not None else None)
    return result


def seconds_remaining(deadline_utc_iso: str, now: datetime | None = None) -> int:
    """Whole seconds left until an ISO-8601 UTC deadline (never negative).

    The deadline is the SERVER's authoritative ``deadline_utc_iso`` from
    ``start_quiz``; the UI recomputes the remaining time locally each tick so a
    page refresh or rerun glitch can never extend the clock. ``now`` defaults to
    the current UTC time; tests pin it.
    """
    now = now or datetime.now(timezone.utc)
    deadline = datetime.fromisoformat(deadline_utc_iso)
    return max(0, int((deadline - now).total_seconds()))


def format_countdown(seconds: int) -> str:
    """Render remaining seconds as ``MM:SS`` (e.g. 872 -> ``14:32``)."""
    seconds = max(0, int(seconds))
    minutes, secs = divmod(seconds, 60)
    return f"{minutes:02d}:{secs:02d}"


def countdown_is_warning(seconds: int) -> bool:
    """True once the remaining time is within the warning window (< 2 minutes)."""
    return seconds <= COUNTDOWN_WARNING_SECONDS


def split_recommendations(recs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Partition recommendations into (videos, articles) by their `kind`."""
    videos = [r for r in recs if r.get("kind") == "video"]
    articles = [r for r in recs if r.get("kind") == "article"]
    return videos, articles


# Per-kind display label + the env var to check when that search backend fails.
_RECOMMENDATION_SOURCES: dict[str, tuple[str, str]] = {
    "video": ("YouTube", "YOUTUBE_API_KEY"),
    "article": ("Tavily", "TAVILY_API_KEY"),
}


def recommendation_notice(kind: str, search_errors: list[dict]) -> str:
    """Explain why a recommendation group is empty — never a bare header.

    If ``search_errors`` records a failure for this ``kind`` (video/article), the
    message names the backend and the env var to check; otherwise it falls back to
    a generic "nothing could be generated" line. Callers render this (as an
    ``st.info``) only when the group actually has no items.
    """
    for err in search_errors or []:
        if err.get("kind") == kind:
            label, key = _RECOMMENDATION_SOURCES.get(kind, (kind, "the API key"))
            reason = err.get("message") or "unknown error"
            return f"{label} search failed: {reason} — check {key}."
    return "No recommendations could be generated for this attempt."


def per_topic_rows(
    per_topic_accuracy: dict[str, float],
    enabled_topics: list[dict],
    gap_topics: list[str],
) -> list[dict]:
    """Shape per-topic accuracy into sorted rows for the results bar chart.

    Each row is {topic_id, name, accuracy, is_gap}. Topics are ordered by the
    enabled_topics order (falling back to any extra ids in the accuracy map),
    names resolved from enabled_topics, and `is_gap` flags the weak topics.
    """
    names = {t["id"]: t.get("name", t["id"]) for t in enabled_topics}
    gaps = set(gap_topics or [])

    ordered_ids = [t["id"] for t in enabled_topics if t["id"] in per_topic_accuracy]
    for tid in per_topic_accuracy:
        if tid not in ordered_ids:
            ordered_ids.append(tid)

    return [
        {
            "topic_id": tid,
            "name": names.get(tid, tid),
            "accuracy": float(per_topic_accuracy.get(tid, 0.0)),
            "is_gap": tid in gaps,
        }
        for tid in ordered_ids
    ]


def history_rows(attempts: list[dict]) -> list[dict]:
    """Shape attempt records into table rows: number, date, score %, result, gaps."""
    rows: list[dict] = []
    for a in attempts:
        gaps = a.get("gap_topics") or []
        rows.append(
            {
                "Attempt": a.get("attempt_number", "?"),
                "Date": str(a.get("timestamp", ""))[:19],
                "Score": f"{a.get('score', 0.0):.0%}",
                "Result": "PASS" if a.get("passed") else "FAIL",
                "Gap topics": ", ".join(gaps) if gaps else "—",
            }
        )
    return rows


def history_scores(attempts: list[dict]) -> list[float]:
    """Return the ordered list of scores for the history trend line chart."""
    return [float(a.get("score", 0.0)) for a in attempts]


def accuracy_band(fraction: float) -> str:
    """Classify an accuracy/score fraction (0-1) into a colour band name.

    Returns "danger" below the gap threshold (60%), "warning" between the gap and
    pass thresholds (60-69%), and "success" at or above the pass mark (70%). The
    band names key into ``ui_theme.COLORS`` so the gauge, per-topic bars, and
    chips all colour consistently from one rule.
    """
    if fraction >= PASS_THRESHOLD:
        return "success"
    if fraction >= GAP_THRESHOLD:
        return "warning"
    return "danger"


def youtube_id(url: str) -> str | None:
    """Extract the 11-char YouTube video id from a watch or youtu.be URL.

    Handles the two stored forms — ``https://www.youtube.com/watch?v=<id>`` (with
    any extra query params) and ``https://youtu.be/<id>`` (id in the path) — plus
    an ``/embed/<id>`` path for completeness. Returns ``None`` for anything that
    isn't a recognisable YouTube video link so the caller can degrade gracefully
    (hide the thumbnail, keep the card).
    """
    if not url or not isinstance(url, str):
        return None
    try:
        parsed = urlparse(url.strip())
    except (ValueError, TypeError):
        return None

    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    candidate: str | None = None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        if parsed.path == "/watch":
            candidate = (parse_qs(parsed.query).get("v") or [None])[0]
        elif parsed.path.startswith(("/embed/", "/v/", "/shorts/")):
            candidate = parsed.path.split("/")[2]

    if candidate and re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
        return candidate
    return None


def youtube_thumbnail(url: str) -> str | None:
    """Return the medium-quality thumbnail URL for a YouTube link, or ``None``.

    Thin wrapper over ``youtube_id``: a resolvable id yields
    ``https://img.youtube.com/vi/<id>/mqdefault.jpg``; an unrecognised URL yields
    ``None`` so the card renders without an image instead of a broken one.
    """
    vid = youtube_id(url)
    return f"https://img.youtube.com/vi/{vid}/mqdefault.jpg" if vid else None


def domain(url: str) -> str:
    """Return the bare hostname of a URL (``www.`` stripped) for an article source.

    e.g. ``https://blog.langchain.dev/post?x=1`` -> ``blog.langchain.dev``. An
    empty or unparseable URL yields an empty string so the source line just
    disappears rather than showing junk.
    """
    if not url or not isinstance(url, str):
        return ""
    try:
        netloc = urlparse(url.strip()).netloc
    except (ValueError, TypeError):
        return ""
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc


def friendly_error(exc: Exception) -> str:
    """Turn an exception into a one-line, user-facing message (no stack trace).

    The service's key/config errors (RuntimeError, ValueError) already carry a
    clear message naming the missing env var, so we surface that text directly;
    anything unexpected is wrapped with a generic prefix.
    """
    message = str(exc).strip()
    if isinstance(exc, (RuntimeError, ValueError, KeyError)) and message:
        return message.strip("'\"")
    return f"Something went wrong: {message or type(exc).__name__}"
