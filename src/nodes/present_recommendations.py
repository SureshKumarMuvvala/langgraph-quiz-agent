"""present_recommendations node — prints the targeted study plan.

Reads state: score, gap_topics, gap_summary, enabled_topics, recommendations.
Writes state: nothing (side-effecting print only).

Runs after the two parallel search nodes have merged their picks into
`recommendations`. Splits them into videos and articles and prints a clean block.
"""

from __future__ import annotations

from src.state import QuizState


def _print_group(header: str, items: list[dict], names: dict[str, str]) -> None:
    """Print one labelled group (videos or articles) of recommendations."""
    print(f"\n{header}")
    if not items:
        print("  (none found)")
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

    _print_group("🎬 Videos", videos, names)
    _print_group("📄 Articles", articles, names)

    return {}
