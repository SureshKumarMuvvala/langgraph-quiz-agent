"""present_recommendations node — prints the targeted study plan.

Reads state: score, gap_topics, gap_summary, enabled_topics, recommendations,
search_errors.
Writes state: nothing (side-effecting print only).

Runs after the two parallel search nodes have merged their picks into
`recommendations`. Splits them into videos and articles and prints a clean block.
When a group is empty it never prints a bare header over nothing: it explains WHY
(a recorded search failure names the backend + key to check, otherwise a generic
"nothing could be generated" line), mirroring the Streamlit UI.
"""

from __future__ import annotations

from src.state import QuizState

# Per-kind label + env var to check, for explaining a failed/empty search group.
_SOURCE_HINTS = {
    "video": ("YouTube", "YOUTUBE_API_KEY"),
    "article": ("Tavily", "TAVILY_API_KEY"),
}


def _empty_notice(kind: str, search_errors: list[dict]) -> str:
    """One line explaining an empty group — a recorded failure, else generic."""
    for err in search_errors:
        if err.get("kind") == kind:
            label, key = _SOURCE_HINTS.get(kind, (kind, "the API key"))
            reason = err.get("message") or "unknown error"
            return f"{label} search failed: {reason} — check {key}."
    return "No recommendations could be generated for this attempt."


def _print_group(
    header: str,
    kind: str,
    items: list[dict],
    names: dict[str, str],
    search_errors: list[dict],
) -> None:
    """Print one labelled group (videos or articles) of recommendations."""
    print(f"\n{header}")
    if not items:
        print(f"  {_empty_notice(kind, search_errors)}")
        return
    for rec in items:
        topic_name = names.get(rec.get("gap_topic_id", ""), rec.get("gap_topic_id", ""))
        print(f"  • {rec.get('title', '')}")
        print(f"    {rec.get('url', '')}")
        print(f"    why: {rec.get('why', '')}  [{topic_name}]")


def present_recommendations_node(state: QuizState, *, verbose: bool = True) -> dict:
    """Print the below-threshold study plan (gap topics + videos + articles).

    Reads state: score, gap_topics, gap_summary, enabled_topics, recommendations.
    Writes state: nothing.

    `verbose` gates the printed study plan; it defaults to True so the graph and
    CLI print as before, while the service layer passes verbose=False.
    """
    if not verbose:
        return {}

    score = state.get("score", 0.0)
    names = {t["id"]: t["name"] for t in state.get("enabled_topics") or []}
    gap_topics = state.get("gap_topics") or []
    recommendations = state.get("recommendations") or []
    search_errors = state.get("search_errors") or []

    print("\n" + "=" * 60)
    print(f"📉 Score below 70% ({score:.0%}) — targeted study plan")
    print("=" * 60)

    print("\nKnowledge gaps to close:")
    if gap_topics:
        for tid in gap_topics:
            print(f"  - {names.get(tid, tid)}")
    else:
        print("  (none identified)")

    gap_summary = state.get("gap_summary") or ""
    if gap_summary:
        print(f"\nWhat to focus on:\n  {gap_summary}")

    videos = [r for r in recommendations if r.get("kind") == "video"]
    articles = [r for r in recommendations if r.get("kind") == "article"]

    _print_group("🎬 Videos", "video", videos, names, search_errors)
    _print_group("📄 Articles", "article", articles, names, search_errors)

    return {}
