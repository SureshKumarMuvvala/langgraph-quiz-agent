# LangGraph Quiz Agent

A CLI agent that quizzes you (20 multiple-choice questions) on the LangGraph
topics you've marked complete, grades you, and — when you score below 70% —
pinpoints your per-topic knowledge gaps and finds **3 YouTube videos + 3
articles** targeting those exact gaps. Every retake regenerates a fresh quiz
(biased toward your previous gaps) and refreshes the recommendations.

Questions are generated fresh each run by Claude via structured output (never
hardcoded), tagged with a topic from `topics.yaml`, and kept strictly within the
scope of the [LangGraph Python docs](https://docs.langchain.com/oss/python/langgraph/).
Each attempt is persisted to `attempts/attempt_N.json` for history and retake
biasing.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system context, the LangGraph
  flow (with the `operator.add` reducer), a failing-attempt sequence diagram,
  the `QuizState` / `topics.yaml` / attempt schemas, and design decisions.
- [`docs/SITEMAP.md`](docs/SITEMAP.md) — the Streamlit UI map: every screen, its
  elements, the `QuizService` call behind it, and its `st.session_state` reads/writes.
- [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md) — a 5–7 minute mentor demo script
  with per-beat talking points and Q&A prep.

## System context

```mermaid
flowchart TB
    Learner(["Learner"])

    subgraph Frontends["Front-ends"]
        CLI["CLI (main.py)"]
        UI["Streamlit UI (app.py)"]
    end

    subgraph Core["Application core"]
        Service["QuizService (src/service.py)"]
        Graph["LangGraph StateGraph (src/graph.py)"]
        Nodes["Nodes (src/nodes/*.py)"]
        LLMSeam["LLM seam (src/llm.py)"]
        SearchSeam["Search seam (src/search_clients.py)"]
    end

    subgraph External["External systems"]
        Anthropic["Anthropic — claude-sonnet-4-6"]
        OpenAI["OpenAI — gpt-4o-mini"]
        YouTube["YouTube Data API v3"]
        Tavily["Tavily search"]
    end

    subgraph Storage["Local files"]
        Topics["topics.yaml"]
        Attempts["attempts/ store"]
    end

    Learner --> CLI
    Learner --> UI
    UI --> Service
    CLI --> Graph
    Service --> Nodes
    Graph --> Nodes

    Nodes --> LLMSeam
    Nodes --> SearchSeam
    Nodes --> Topics
    Nodes --> Attempts

    LLMSeam --> Anthropic
    LLMSeam --> OpenAI
    SearchSeam --> YouTube
    SearchSeam --> Tavily
```

## Setup

Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

```bash
# 1. Install dependencies (creates the .venv from uv.lock)
uv sync

# 2. Create your .env from the template
cp .env.example .env

# 3. Fill in the three API keys in .env
#    ANTHROPIC_API_KEY=...
#    YOUTUBE_API_KEY=...
#    TAVILY_API_KEY=...
```

### Where to get the keys

- **`ANTHROPIC_API_KEY`** — [console.anthropic.com](https://console.anthropic.com)
  → *API Keys*. Powers question generation and resource ranking
  (model: `claude-sonnet-4-6`).
- **`YOUTUBE_API_KEY`** — a **YouTube Data API v3** key from the
  [Google Cloud Console](https://console.cloud.google.com/): create/select a
  project → *APIs & Services* → *Library* → enable **"YouTube Data API v3"** →
  *Credentials* → *Create credentials* → *API key*. Free tier: 10,000 units/day.
- **`TAVILY_API_KEY`** — sign up at [tavily.com](https://tavily.com) and copy the
  key from your dashboard. A free tier is available.

The keys are only needed at **runtime**. The test suite mocks every LLM and
search call, so `uv run pytest` never touches the network or needs keys.

## Choosing which topics to quiz on

Open `topics.yaml` and flip a topic's `completed` flag to `true` as you finish
it — the quiz only draws from completed topics:

```yaml
topics:
  - {id: overview,   name: "LangGraph Overview & Core Concepts", completed: true}   # quizzed
  - {id: graph_api,  name: "Graph API — StateGraph, nodes, edges", completed: true}  # quizzed
  - {id: persistence, name: "Persistence & Checkpointers",        completed: false}  # skipped
```

The same file holds the quiz knobs under `quiz:` — `num_questions`,
`pass_threshold` (default 0.70), `gap_topic_threshold` (below this a topic counts
as a gap, default 0.60), `retake_gap_bias` (share of retake questions steered at
previous gaps), and `num_videos` / `num_articles`.

## Running

```bash
uv run python main.py            # take the 20-question quiz (default, CLI)
uv run python main.py --history  # print past attempts + a score trend
uv run python main.py --graph    # print the graph's mermaid diagram
uv run python main.py --provider openai   # override the LLM provider for one run
```

During the CLI quiz, answer each question with `a`/`b`/`c`/`d` (or `q` to quit).
On a failing score you'll get a targeted study plan; on a passing score you'll be
congratulated and recommendations are skipped. Either way the attempt is saved.

### Web UI (Streamlit)

```bash
uv run streamlit run app.py      # Home -> Quiz -> Results -> History in the browser
```

The web app is a thin shell over `QuizService`: pick a provider on the Home
screen, answer the 20 questions one at a time, and see your score, per-topic
accuracy, wrong-answer review, and (on a fail) the 3 videos + 3 articles. See
[`docs/SITEMAP.md`](docs/SITEMAP.md) for the full screen map.

## Running the tests

```bash
uv run pytest -q
```

All external seams (Claude, YouTube, Tavily, and keyboard input) are mocked, so
the suite runs fully offline. `tests/test_e2e.py` drives the compiled graph end
to end through the fail, pass, and retake scenarios.

## Architecture

Built as a LangGraph `StateGraph`. `grade` conditionally routes to a
celebrate-or-remediate branch; on the failing branch `search_youtube` and
`search_articles` fan out in parallel and merge their picks via an
`operator.add` reducer on the `recommendations` state key before both branches
converge on `save_attempt`.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	load_config(load_config)
	generate_quiz(generate_quiz)
	administer_test(administer_test)
	grade(grade)
	congratulate(congratulate)
	analyze_gaps(analyze_gaps)
	search_youtube(search_youtube)
	search_articles(search_articles)
	present_recommendations(present_recommendations)
	save_attempt(save_attempt)
	__end__([<p>__end__</p>]):::last
	__start__ --> load_config;
	administer_test --> grade;
	analyze_gaps --> search_articles;
	analyze_gaps --> search_youtube;
	congratulate --> save_attempt;
	generate_quiz --> administer_test;
	grade -.-> analyze_gaps;
	grade -.-> congratulate;
	load_config --> generate_quiz;
	present_recommendations --> save_attempt;
	search_articles --> present_recommendations;
	search_youtube --> present_recommendations;
	save_attempt --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

The dotted edges out of `grade` are the conditional route: `passed` → `congratulate`,
otherwise → `analyze_gaps`.
