"""Shared machinery for the two parallel recommendation search nodes.

`search_youtube` and `search_articles` are structurally identical — write queries
from the gaps, run them through a search client, dedupe, then have Claude rank the
best candidates — differing only in which search function they call, how many
picks they keep, and the `kind` tag. That common flow lives here in
`gather_recommendations`; the node modules are thin adapters over it.

All LLM access goes through `src.llm.generate_structured` (the mockable seam) and
all network access through the injected `search_fn` (a `src.search_clients`
function the tests monkeypatch), so nothing here touches the network in tests.
"""

from __future__ import annotations

from typing import Callable, Literal

from src import llm
from src.models import RankedPicks, Recommendation, SearchQueries

# Only the worst few gaps drive the search; more would dilute the queries.
_MAX_GAP_TOPICS = 3
# Results pulled per query before deduping/ranking.
_RESULTS_PER_QUERY = 5


def _query_prompt(
    top_gaps: list[str],
    gap_summary: str,
    names: dict[str, str],
    kind: str,
) -> str:
    """Prompt Claude to write 1-2 specific search queries per gap topic."""
    gap_lines = [f"- {tid} | {names.get(tid, tid)}" for tid in top_gaps]
    medium = "YouTube videos" if kind == "video" else "articles/tutorials"
    return f"""A learner is studying LangGraph (Python) and just failed a quiz.
We need to find {medium} that target their SPECIFIC knowledge gaps.

Their weakest topics (topic_id | name):
{chr(10).join(gap_lines)}

Diagnosis of what they misunderstand:
{gap_summary or "(no summary available)"}

Write 1-2 tight, specific search queries for EACH gap topic above. Each query
must be concrete and target the exact concept the learner is missing — e.g.
"LangGraph interrupt resume Command tutorial", NOT a vague "LangGraph tutorial".
Tag every query with the gap_topic_id it addresses (use the ids listed above)."""


def _rank_prompt(
    candidates: list[dict],
    top_gaps: list[str],
    gap_summary: str,
    names: dict[str, str],
    kind: str,
    num_pick: int,
) -> str:
    """Prompt Claude to pick the best `num_pick` candidates for the gaps."""
    gap_lines = [f"- {tid} | {names.get(tid, tid)}" for tid in top_gaps]
    medium = "videos" if kind == "video" else "articles"

    blocks = []
    for c in candidates:
        extra = c.get("channel") or c.get("snippet") or ""
        blocks.append(
            f"url: {c['url']}\n  title: {c.get('title', '')}\n  context: {extra}"
        )

    return f"""A learner is studying LangGraph (Python). Their weakest topics
(topic_id | name):
{chr(10).join(gap_lines)}

Diagnosis of what they misunderstand:
{gap_summary or "(no summary available)"}

Here are candidate {medium} (each with its url):

{chr(10).join(blocks)}

Pick the {num_pick} BEST {medium} for closing these specific gaps. For each pick:
- Copy its url EXACTLY as given above.
- Set gap_topic_id to the single gap topic (from the ids above) it best addresses.
- Write a one-line "why" tying it to the learner's specific gap.
Return at most {num_pick} picks, the strongest first, and do not invent urls."""


def gather_recommendations(
    state: dict,
    *,
    kind: Literal["video", "article"],
    search_fn: Callable[[str, int], list[dict]],
    num_pick: int,
) -> list[dict]:
    """Build up to `num_pick` recommendations of `kind` for the learner's gaps.

    Reads gap_topics, gap_summary and enabled_topics from `state`. Writes queries
    with Claude, runs each through `search_fn`, dedupes candidates by url, then
    asks Claude to rank the best ones — each mapped to a gap topic with a reason.

    Returns a list of serialized `Recommendation` dicts (never more than
    `num_pick`). Returns an empty list when there are no gaps or no candidates.
    """
    top_gaps = (state.get("gap_topics") or [])[:_MAX_GAP_TOPICS]
    if not top_gaps:
        return []

    gap_summary = state.get("gap_summary") or ""
    names = {t["id"]: t["name"] for t in state.get("enabled_topics") or []}

    query_set = llm.generate_structured(
        _query_prompt(top_gaps, gap_summary, names, kind), SearchQueries
    )

    # Run every query and dedupe candidates by url, keeping first-seen order.
    candidates: dict[str, dict] = {}
    for sq in query_set.queries:
        for result in search_fn(sq.query, _RESULTS_PER_QUERY):
            url = result.get("url")
            if url and url not in candidates:
                candidates[url] = result

    if not candidates:
        return []

    candidate_list = list(candidates.values())
    ranked = llm.generate_structured(
        _rank_prompt(candidate_list, top_gaps, gap_summary, names, kind, num_pick),
        RankedPicks,
    )

    gap_set = set(top_gaps)
    recommendations: list[dict] = []
    seen_urls: set[str] = set()
    for pick in ranked.picks:
        candidate = candidates.get(pick.url)
        # Ignore hallucinated urls, repeats, or picks tied to a non-gap topic.
        if candidate is None or pick.url in seen_urls:
            continue
        if pick.gap_topic_id not in gap_set:
            continue
        seen_urls.add(pick.url)
        recommendations.append(
            Recommendation(
                kind=kind,
                title=candidate.get("title", ""),
                url=pick.url,
                gap_topic_id=pick.gap_topic_id,
                why=pick.why,
            ).model_dump()
        )
        if len(recommendations) >= num_pick:
            break

    return recommendations
