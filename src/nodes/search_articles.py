"""search_articles node — finds articles targeting the learner's knowledge gaps.

Reads state: gap_topics, gap_summary, enabled_topics.
Writes state: recommendations (APPENDS article Recommendation dicts),
search_errors (APPENDS one error record if the search fails).

Runs in PARALLEL with search_youtube on the failing branch. It therefore writes
ONLY the `recommendations` / `search_errors` keys (both merged by `operator.add`
reducers on QuizState) and no other shared key. The heavy lifting lives in the
shared `gather_recommendations` helper; this node just supplies the Tavily
article search client, the "article" kind, and the num_articles budget from
topics.yaml.

If the search raises (bad/missing key, quota, network), the node does NOT
silently contribute zero items: it logs a one-line warning and records a
structured error into `search_errors` so the UI/CLI can explain the empty
section instead of rendering a bare header. Because the two search nodes are
independent, a YouTube failure never suppresses the article results and vice
versa.
"""

from __future__ import annotations

import logging

from src import search_clients
from src.config import load_config
from src.nodes._recommend import gather_recommendations
from src.state import QuizState

logger = logging.getLogger(__name__)


def search_articles_node(state: QuizState, *, quiz_config: dict | None = None) -> dict:
    """Search the web for articles closing the learner's gaps and append them.

    Reads state: gap_topics, gap_summary, enabled_topics.
    Writes state: recommendations (append-only; kind="article"), and on failure
    search_errors (append-only; one {"kind": "article", "source": "tavily", ...}).

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies num_articles;
    it defaults to loading topics.yaml so the graph can call the node with just
    `state`, while tests inject a config.
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]

    try:
        recommendations = gather_recommendations(
            state,
            kind="article",
            search_fn=search_clients.article_search,
            num_pick=quiz_config["num_articles"],
        )
    except Exception as exc:  # noqa: BLE001 — one failing search must not sink the node
        gap_topics = state.get("gap_topics") or []
        logger.warning(
            "Article search failed for gaps %s: %s: %s",
            gap_topics,
            type(exc).__name__,
            exc,
        )
        return {
            "recommendations": [],
            "search_errors": [
                {
                    "kind": "article",
                    "source": "tavily",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            ],
        }
    return {"recommendations": recommendations}
