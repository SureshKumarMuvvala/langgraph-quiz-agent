"""LangGraph StateGraph assembly.

Wires the ten quiz nodes into the flow specified in CLAUDE.md:

    START -> load_config -> generate_quiz -> administer_test -> grade
      grade --passed=True--> congratulate --------------------┐
      grade --passed=False-> analyze_gaps -> [search_youtube  │
                              || search_articles] (parallel)  │
                              -> present_recommendations ------┤
                                                     save_attempt -> END

The two search nodes fan out from analyze_gaps and fan back in at
present_recommendations; the `operator.add` reducer on QuizState.recommendations
merges their appended picks safely. Every node is called with just `state` — the
per-node `quiz_config` seams default to loading topics.yaml at runtime.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.nodes.administer_test import administer_test_node
from src.nodes.analyze_gaps import analyze_gaps_node
from src.nodes.congratulate import congratulate_node
from src.nodes.generate_quiz import generate_quiz_node
from src.nodes.grade import grade_node
from src.nodes.load_config import load_config_node
from src.nodes.present_recommendations import present_recommendations_node
from src.nodes.save_attempt import save_attempt_node
from src.nodes.search_articles import search_articles_node
from src.nodes.search_youtube import search_youtube_node
from src.state import QuizState


def route_after_grade(state: QuizState) -> str:
    """Branch on the graded result: pass -> congratulate, fail -> analyze_gaps.

    Reads state: passed. Returns the name of the next node so
    `add_conditional_edges` can route between the celebrate and remediate paths.
    """
    return "congratulate" if state.get("passed") else "analyze_gaps"


def build_graph():
    """Build and compile the quiz StateGraph.

    Returns the compiled graph, ready to `.invoke(...)`. Nodes and edges mirror
    the architecture in CLAUDE.md exactly; see the module docstring for the flow.
    """
    builder = StateGraph(QuizState)

    builder.add_node("load_config", load_config_node)
    builder.add_node("generate_quiz", generate_quiz_node)
    builder.add_node("administer_test", administer_test_node)
    builder.add_node("grade", grade_node)
    builder.add_node("congratulate", congratulate_node)
    builder.add_node("analyze_gaps", analyze_gaps_node)
    builder.add_node("search_youtube", search_youtube_node)
    builder.add_node("search_articles", search_articles_node)
    builder.add_node("present_recommendations", present_recommendations_node)
    builder.add_node("save_attempt", save_attempt_node)

    builder.add_edge(START, "load_config")
    builder.add_edge("load_config", "generate_quiz")
    builder.add_edge("generate_quiz", "administer_test")
    builder.add_edge("administer_test", "grade")

    builder.add_conditional_edges(
        "grade",
        route_after_grade,
        {"congratulate": "congratulate", "analyze_gaps": "analyze_gaps"},
    )

    # Parallel fan-out to the two search nodes, then fan-in.
    builder.add_edge("analyze_gaps", "search_youtube")
    builder.add_edge("analyze_gaps", "search_articles")
    builder.add_edge("search_youtube", "present_recommendations")
    builder.add_edge("search_articles", "present_recommendations")

    # Both branches converge on save_attempt, the terminal node.
    builder.add_edge("congratulate", "save_attempt")
    builder.add_edge("present_recommendations", "save_attempt")
    builder.add_edge("save_attempt", END)

    return builder.compile()
