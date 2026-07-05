"""search_youtube node — finds videos targeting the learner's knowledge gaps.

Reads state: gap_topics, gap_summary, enabled_topics.
Writes state: recommendations (APPENDS video Recommendation dicts).

Runs in PARALLEL with search_articles on the failing branch. It therefore writes
ONLY the `recommendations` key (merged by the `operator.add` reducer on
QuizState) and no other shared key. The heavy lifting lives in the shared
`gather_recommendations` helper; this node just supplies the YouTube search
client, the "video" kind, and the num_videos budget from topics.yaml.
"""

from __future__ import annotations

from src import search_clients
from src.config import load_config
from src.nodes._recommend import gather_recommendations
from src.state import QuizState


def search_youtube_node(state: QuizState, *, quiz_config: dict | None = None) -> dict:
    """Search YouTube for videos closing the learner's gaps and append them.

    Reads state: gap_topics, gap_summary, enabled_topics.
    Writes state: recommendations (append-only; kind="video").

    `quiz_config` (the parsed `quiz` block from topics.yaml) supplies num_videos;
    it defaults to loading topics.yaml so the graph can call the node with just
    `state`, while tests inject a config.
    """
    if quiz_config is None:
        quiz_config = load_config()["quiz"]

    recommendations = gather_recommendations(
        state,
        kind="video",
        search_fn=search_clients.youtube_search,
        num_pick=quiz_config["num_videos"],
    )
    return {"recommendations": recommendations}
