"""search_youtube node — finds videos targeting the learner's knowledge gaps.

Reads state: gap_topics, gap_summary, enabled_topics.
Writes state: recommendations (APPENDS video Recommendation dicts),
search_errors (APPENDS one error record if the search fails).

Runs in PARALLEL with search_articles on the failing branch. It therefore writes
ONLY the `recommendations` / `search_errors` keys (both merged by `operator.add`
reducers on QuizState) and no other shared key. The heavy lifting lives in the
shared `gather_recommendations` helper; this node just supplies the YouTube
search client, the "video" kind, and the num_videos budget from topics.yaml.

If the search raises (bad/missing key, quota, network), the node does NOT
silently contribute zero items: it logs a one-line warning and records a
structured error into `search_errors` so the UI/CLI can explain the empty
section instead of rendering a bare header.
"""

from __future__ import annotations

import logging

from src import search_clients
from src.config import load_config
from src.nodes._recommend import gather_recommendations
from src.state import QuizState

logger = logging.getLogger(__name__)


def search_youtube_node(state: QuizState, *, quiz_config: dict | None = None) -> dict:
    """Search YouTube for videos closing the learner's gaps and append them.

    Reads state: gap_topics, gap_summary, enabled_topics.
    Writes state: recommendations (append-only; kind="video"), and on failure
    search_errors (append-only; one {"kind": "video", "source": "youtube", ...}).

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies num_videos;
    it defaults to loading topics.yaml so the graph can call the node with just
    `state`, while tests inject a config.
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]

    try:
        recommendations = gather_recommendations(
            state,
            kind="video",
            search_fn=search_clients.youtube_search,
            num_pick=quiz_config["num_videos"],
        )
    except Exception as exc:  # noqa: BLE001 — one failing search must not sink the node
        gap_topics = state.get("gap_topics") or []
        logger.warning(
            "YouTube search failed for gaps %s: %s: %s",
            gap_topics,
            type(exc).__name__,
            exc,
        )
        return {
            "recommendations": [],
            "search_errors": [
                {
                    "kind": "video",
                    "source": "youtube",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            ],
        }
    return {"recommendations": recommendations}
