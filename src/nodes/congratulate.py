"""congratulate node — prints a pass message on the score>=threshold branch.

Reads state: score.
Writes state: nothing (side-effecting print only).

Reached when the learner passes, so no gap analysis or recommendations run; this
node just celebrates the score and notes that recommendations were skipped.
"""

from __future__ import annotations

from src.state import QuizState


def congratulate_node(state: QuizState, *, verbose: bool = True) -> dict:
    """Print a pass message with the score; note recommendations were skipped.

    Reads state: score.
    Writes state: nothing.

    `verbose` gates the printed message; it defaults to True so the graph and CLI
    print as before, while the service layer passes verbose=False.
    """
    score = state.get("score", 0.0)

    if verbose:
        print("\n" + "=" * 60)
        print(f"🎉 You passed! Score: {score:.0%}")
        print("=" * 60)
        print("No knowledge gaps above threshold — recommendations skipped.")

    return {}
