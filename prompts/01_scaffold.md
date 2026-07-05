ORIENTATION (do this first): Read CLAUDE.md fully. This is a fresh session — CLAUDE.md is your only memory of the project's rules. Follow it exactly.

TASK: Scaffold the project.

1. Initialize a Python project with `uv init` (Python 3.11+). Add dependencies:
   langgraph, langchain, langchain-anthropic, google-api-python-client,
   tavily-python, pyyaml, python-dotenv, pydantic. Add pytest as a dev dependency.

2. Create this structure (empty or stub files where implementation comes later):
   - src/__init__.py
   - src/models.py        <- implement NOW, spec below
   - src/state.py         <- implement NOW, spec below
   - src/config.py        (stub)
   - src/llm.py           (stub — will hold a thin wrapper around ChatAnthropic so tests can mock it)
   - src/search_clients.py (stub — thin wrappers for YouTube + Tavily so tests can mock them)
   - src/nodes/__init__.py
   - src/graph.py         (stub)
   - main.py              (stub with a placeholder main() that prints "not implemented yet")
   - tests/__init__.py
   - attempts/.gitkeep
   - .env.example containing ANTHROPIC_API_KEY=, YOUTUBE_API_KEY=, TAVILY_API_KEY=
   - .gitignore covering .env, __pycache__, attempts/*.json, build_logs/, .venv

3. Implement src/models.py EXACTLY as this spec (you may add helper methods but not change fields):

```python
from pydantic import BaseModel, Field
from typing import Literal

class MCQQuestion(BaseModel):
    topic_id: str
    difficulty: Literal["recall", "conceptual", "code_reading"]
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str

class QuizSet(BaseModel):
    questions: list[MCQQuestion] = Field(min_length=20, max_length=20)

class Recommendation(BaseModel):
    kind: Literal["video", "article"]
    title: str
    url: str
    gap_topic_id: str
    why: str
```

4. Implement src/state.py EXACTLY as this spec:

```python
from typing import TypedDict, Annotated
import operator

class QuizState(TypedDict):
    enabled_topics: list[dict]
    attempt_number: int
    previous_gaps: list[str]
    questions: list[dict]
    user_answers: list[int]
    score: float
    per_topic_accuracy: dict[str, float]
    gap_topics: list[str]
    gap_summary: str
    recommendations: Annotated[list[dict], operator.add]
    passed: bool
```

5. Write tests/test_models.py: validate that MCQQuestion rejects 3 or 5 options,
   rejects correct_index=4, and that QuizSet rejects 19 questions.

FINISH: run `uv run pytest -q` and make it pass. Do not start any later feature.
