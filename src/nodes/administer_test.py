"""administer_test node — runs the interactive CLI quiz loop.

Reads state: questions, enabled_topics.
Writes state: user_answers (list[int], each a chosen option index 0-3).

The node walks the questions in order, prints each with its topic name and
A-D options, and collects one answer per question. ALL keyboard input is routed
through the module-level `input_fn` so tests can feed scripted answers without a
TTY (monkeypatch `src.nodes.administer_test.input_fn`). Printing is the only
other side effect; the answer-collection logic itself is pure.
"""

from __future__ import annotations

from src.state import QuizState

# The single input seam. Tests replace this with a scripted callable; the real
# app leaves it as the builtin `input`. Kept module-level (not a parameter) so
# the graph can call the node with just `state`.
input_fn = input

# Option index <-> letter mapping. Exactly four options per the project rules.
_LETTERS = ("a", "b", "c", "d")


def _topic_names(enabled_topics: list[dict]) -> dict[str, str]:
    """Map topic_id -> display name from the enabled-topics list."""
    return {t["id"]: t["name"] for t in enabled_topics}


def _format_question(index: int, total: int, question: dict, topic_name: str) -> str:
    """Render one question (header, body, labelled options) as a printable block.

    `index` is 0-based; the header shows it 1-based as "Q<n>/<total>". Code
    snippets embedded in the question text are printed verbatim.
    """
    lines = [
        f"Q{index + 1}/{total}  [{topic_name}]",
        "",
        question["question"],
        "",
    ]
    for letter, option in zip(_LETTERS, question["options"]):
        lines.append(f"  {letter.upper()}) {option}")
    return "\n".join(lines)


def _prompt_answer(question_number: int) -> int:
    """Prompt until a valid answer is given; return the chosen option index 0-3.

    Accepts a/b/c/d case-insensitively (surrounding whitespace ignored). 'q'
    quits: after a confirmation prompt it raises SystemExit. Any other input is
    rejected with a message and re-prompted.
    """
    while True:
        raw = input_fn("Your answer (a/b/c/d, or q to quit): ").strip().lower()
        if raw in _LETTERS:
            return _LETTERS.index(raw)
        if raw == "q":
            confirm = input_fn("Quit the quiz? Progress will be lost (y/n): ")
            if confirm.strip().lower() in ("y", "yes"):
                raise SystemExit("Quiz aborted by user.")
            continue
        print(f"  '{raw}' is not a valid choice — enter a, b, c, or d.")


def administer_test_node(state: QuizState) -> dict:
    """Administer the quiz interactively and collect the user's answers.

    Reads state: questions, enabled_topics.
    Writes state: user_answers (option index 0-3 for each question, in order).

    Raises:
        SystemExit: if the user chooses to quit and confirms.
    """
    questions = state["questions"]
    names = _topic_names(state.get("enabled_topics") or [])
    total = len(questions)

    answers: list[int] = []
    for i, question in enumerate(questions):
        topic_name = names.get(question["topic_id"], question["topic_id"])
        print()
        print(_format_question(i, total, question, topic_name))
        answers.append(_prompt_answer(i + 1))

    return {"user_answers": answers}
