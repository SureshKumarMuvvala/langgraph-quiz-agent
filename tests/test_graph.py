"""Tests for the StateGraph assembly.

These are structural checks only — the graph is compiled and its nodes/routing
are inspected, but the full flow is NOT invoked here (that would need mocked LLM,
search, and input seams; it's exercised in the end-to-end step). We assert the
node set matches the architecture and the conditional router picks the right
branch for passed=True/False.
"""

from src.graph import build_graph, route_after_grade

EXPECTED_NODES = {
    "load_config",
    "generate_quiz",
    "administer_test",
    "grade",
    "congratulate",
    "analyze_gaps",
    "search_youtube",
    "search_articles",
    "present_recommendations",
    "save_attempt",
}


def test_build_graph_compiles():
    graph = build_graph()
    assert graph is not None
    # A compiled graph exposes get_graph() for introspection/drawing.
    assert graph.get_graph() is not None


def test_node_names_match_architecture():
    graph = build_graph()
    node_names = set(graph.get_graph().nodes)
    # Every architecture node is present (start/end sentinels may also appear).
    assert EXPECTED_NODES <= node_names


def test_mermaid_diagram_renders():
    mermaid = build_graph().get_graph().draw_mermaid()
    assert isinstance(mermaid, str) and mermaid.strip()
    # A couple of the wired nodes should surface in the diagram text.
    assert "grade" in mermaid
    assert "save_attempt" in mermaid


def test_route_after_grade_passed_true_goes_to_congratulate():
    assert route_after_grade({"passed": True}) == "congratulate"


def test_route_after_grade_passed_false_goes_to_analyze_gaps():
    assert route_after_grade({"passed": False}) == "analyze_gaps"


def test_route_after_grade_missing_passed_defaults_to_analyze_gaps():
    assert route_after_grade({}) == "analyze_gaps"
