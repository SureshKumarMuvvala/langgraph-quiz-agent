# Architecture — LangGraph Quiz Agent

## a) Elevator pitch

The LangGraph Quiz Agent quizzes a learner with 20 fresh, Claude-generated
multiple-choice questions drawn only from the LangGraph topics they have marked
complete in `topics.yaml`. It grades the attempt, and when the score falls below
the **70%** pass threshold it diagnoses the learner's *per-topic* knowledge gaps,
then fans out to find **3 YouTube videos + 3 articles** that target those exact
gaps — each resource ranked by Claude and tagged to the gap it closes. Every
attempt is persisted to `attempts/attempt_N.json`, so each retake regenerates a
quiz biased toward the previous gaps and refreshes the recommendations for free.
The same node functions run two ways: a blocking CLI graph (`main.py`) and a
two-phase `QuizService` facade that drives a Streamlit web UI (`app.py`).

---

## b) System context

Actors and systems, and how they connect. `src/llm.py` is the single seam in
front of both LLM providers; `src/search_clients.py` is the single seam in front
of the two search APIs.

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
        Env[".env keys"]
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

    LLMSeam -.reads.-> Env
    SearchSeam -.reads.-> Env
```

**Key rule enforced by this layering:** UI code talks ONLY to `QuizService`;
nodes talk to models ONLY through `src/llm.py` and to search APIs ONLY through
`src/search_clients.py`. Those two files are the sole network seams the test
suite monkeypatches, which is why the whole suite runs offline with no keys.

---

## c) LangGraph flow

This diagram is beautified from the **real** output of
`uv run python main.py --graph` (the compiled graph's `draw_mermaid()`), so the
node names and edges match the code exactly. Solid arrows are unconditional
edges; dotted arrows are the conditional route out of `grade`.

```mermaid
graph TD
    start(["__start__"])
    load_config["load_config"]
    generate_quiz["generate_quiz"]
    administer_test["administer_test"]
    grade["grade"]
    congratulate["congratulate"]
    analyze_gaps["analyze_gaps"]
    search_youtube["search_youtube"]
    search_articles["search_articles"]
    present_recommendations["present_recommendations"]
    save_attempt["save_attempt"]
    stop(["__end__"])

    start --> load_config
    load_config --> generate_quiz
    generate_quiz --> administer_test
    administer_test --> grade

    grade -. "passed == True" .-> congratulate
    grade -. "passed == False" .-> analyze_gaps

    analyze_gaps --> search_youtube
    analyze_gaps --> search_articles
    search_youtube --> present_recommendations
    search_articles --> present_recommendations

    congratulate --> save_attempt
    present_recommendations --> save_attempt
    save_attempt --> stop
```

### The reducer — the key demo talking point

`analyze_gaps` fans out to **two nodes that run in parallel**: `search_youtube`
and `search_articles`. Each returns its own `{"recommendations": [...]}` dict.
If `recommendations` were a plain list, LangGraph would raise a concurrent-update
error (two branches writing the same key in one super-step). Instead the state
key is declared with an `operator.add` reducer:

```python
# src/state.py
recommendations: Annotated[list[dict], operator.add]
```

The `Annotated[..., operator.add]` reducer tells LangGraph: when two branches
both write `recommendations` in the same step, **concatenate** them rather than
overwrite. The two search nodes therefore each write ONLY the `recommendations`
key (no other shared key), fan back in at `present_recommendations`, and their
picks arrive already merged into one list. The route out of `grade` is a
`add_conditional_edges` call whose `route_after_grade(state)` returns
`"congratulate"` when `state["passed"]` is true, else `"analyze_gaps"`
(`src/graph.py`).

> The `QuizService` path does not use the graph runtime, so it reproduces the
> reducer by hand — it calls the two search nodes in sequence and concatenates
> their `recommendations` lists (`merged.extend(...)`), which is exactly what
> `operator.add` would have produced.

---

## d) Sequence — a failing attempt through the Streamlit UI

`QuizService` splits one logical quiz run into two request/response phases so a
browser (which cannot use the CLI's blocking `input()`) can drive it.
`start_quiz` runs `load_config + generate_quiz`; `submit_answers` resumes with
`grade -> analyze_gaps -> search -> present -> save`.

```mermaid
sequenceDiagram
    actor Learner
    participant UI as Streamlit (app.py)
    participant Svc as QuizService
    participant Nodes as Quiz nodes
    participant LLM as src/llm.py
    participant YT as YouTube API
    participant TV as Tavily
    participant Store as attempts/

    Learner->>UI: pick provider, click "Start quiz"
    UI->>Svc: start_quiz(provider)
    Svc->>Nodes: load_config_node(state)
    Nodes-->>Svc: enabled_topics, attempt_number, previous_gaps
    Svc->>Nodes: generate_quiz_node(state)
    Nodes->>LLM: generate_structured(prompt, QuizSet)
    LLM-->>Nodes: 20 validated MCQs
    Nodes-->>Svc: questions (with answer key)
    Svc-->>UI: session_id + questions (correct_index/explanation STRIPPED)

    Learner->>UI: answer all 20, click "Submit quiz"
    UI->>Svc: submit_answers(session_id, answers)
    Svc->>Nodes: grade_node(state, verbose=False)
    Nodes-->>Svc: score, per_topic_accuracy, passed=False

    Note over Svc,TV: failing branch — score < 70%
    Svc->>Nodes: analyze_gaps_node(state)
    Nodes->>LLM: generate_text(gap-diagnosis prompt)
    LLM-->>Nodes: gap_summary
    Nodes-->>Svc: gap_topics (worst-first), gap_summary

    Svc->>Nodes: search_youtube_node(state)
    Nodes->>LLM: generate_structured(query prompt, SearchQueries)
    LLM-->>Nodes: search queries
    Nodes->>YT: youtube_search(query) per query
    YT-->>Nodes: candidate videos
    Nodes->>LLM: generate_structured(rank prompt, RankedPicks)
    LLM-->>Nodes: 3 ranked video picks

    Svc->>Nodes: search_articles_node(state)
    Nodes->>LLM: generate_structured(query prompt, SearchQueries)
    LLM-->>Nodes: search queries
    Nodes->>TV: article_search(query) per query
    TV-->>Nodes: candidate articles
    Nodes->>LLM: generate_structured(rank prompt, RankedPicks)
    LLM-->>Nodes: 3 ranked article picks

    Note over Svc: recommendations concatenated (the operator.add reducer, by hand)
    Svc->>Nodes: present_recommendations_node(state, verbose=False)
    Svc->>Nodes: save_attempt_node(state, verbose=False)
    Nodes->>Store: write attempt_N.json
    Svc-->>UI: results + 3 videos + 3 articles + wrong-answer review
    UI-->>Learner: score, per-topic chart, study plan
```

Each search node makes **two** LLM calls (write queries, then rank candidates)
around the actual API search — six LLM calls total on a failing attempt
(1 quiz gen + 1 gap summary + 2 per search node), plus the two web searches.

---

## e) Data & state

### `QuizState` (src/state.py)

The single `TypedDict` threaded through every node. "Written by" / "Read by"
are the node functions, matching each node's docstring.

| Field | Type | Written by | Read by |
|---|---|---|---|
| `enabled_topics` | `list[dict]` | `load_config` | `generate_quiz`, `grade`, `analyze_gaps`, `search_youtube`, `search_articles`, `administer_test`, `present_recommendations` |
| `attempt_number` | `int` | `load_config` | `save_attempt` |
| `previous_gaps` | `list[str]` | `load_config` | `generate_quiz` |
| `questions` | `list[dict]` | `generate_quiz` | `administer_test`, `grade`, `analyze_gaps`, `save_attempt` |
| `user_answers` | `list[int]` | `administer_test` (CLI) / `submit_answers` (service) | `grade`, `analyze_gaps`, `save_attempt` |
| `score` | `float` | `grade` | `congratulate`, `present_recommendations`, `save_attempt` |
| `per_topic_accuracy` | `dict[str, float]` | `grade` | `analyze_gaps`, `save_attempt` |
| `gap_topics` | `list[str]` | `analyze_gaps` | `search_youtube`, `search_articles`, `present_recommendations`, `save_attempt` |
| `gap_summary` | `str` | `analyze_gaps` | `search_youtube`, `search_articles`, `present_recommendations`, `save_attempt` |
| `recommendations` | `Annotated[list[dict], operator.add]` | `search_youtube`, `search_articles` (append-only) | `present_recommendations`, `save_attempt` |
| `search_errors` | `Annotated[list[dict], operator.add]` | `search_youtube`, `search_articles` (append-only, only on a failed search) | `present_recommendations`, UI results |
| `passed` | `bool` | `grade` | `route_after_grade`, `analyze_gaps`, `congratulate`, `save_attempt` |
| `timer_enabled` | `bool` | `load_config` (from `quiz.timer`) | `administer_test`, `QuizService`, `save_attempt` |
| `time_limit_minutes` | `int` | `load_config` | `administer_test`, `QuizService`, `save_attempt` |
| `timer_grace_seconds` | `int` | `load_config` | `administer_test`, `QuizService` |
| `duration_seconds` | `int` | `administer_test` (CLI) / `QuizService` (web) | `save_attempt` |
| `timed_out` | `bool` | `administer_test` (CLI) / `QuizService` (web) | `save_attempt` |

All five timer fields are absent-by-default: when `quiz.timer` is disabled or
missing, `timer_enabled` is `False`, no deadline is tracked, and every downstream
path keeps exactly its pre-timer behavior.

### `topics.yaml` schema

```yaml
llm:                         # optional block; provider resolution defaults to anthropic
  provider: anthropic        # anthropic | openai

quiz:                        # required; every key validated by src/config.py
  num_questions: 20          # positive int
  pass_threshold: 0.70       # float in [0,1]; score below this -> recommendations flow
  gap_topic_threshold: 0.60  # float in [0,1]; per-topic accuracy below this = a gap
  retake_gap_bias: 0.40      # float in [0,1]; share of retake questions aimed at prior gaps
  num_videos: 3              # positive int
  num_articles: 3            # positive int
  timer:                     # optional; absent/disabled -> untimed (pre-timer behavior)
    enabled: true            # bool — the single backend switch (no UI mirror)
    minutes: 20              # positive int — whole-quiz time limit
    grace_seconds: 15        # non-negative int — slack before a submit counts late

topics:                      # required, non-empty list; unique ids
  - {id: overview,  name: "LangGraph Overview & Core Concepts", completed: true}
  - {id: graph_api, name: "Graph API — StateGraph, nodes, edges", completed: true}
  - {id: persistence, name: "Persistence & Checkpointers", completed: false}
```

Each topic is `{id: str, name: str, completed: bool}`. Only `completed: true`
topics are quizzed (`enabled_topics`); an empty enabled set raises `ValueError`.

### `attempts/attempt_N.json` schema

Written by `save_attempt_node`. Real-shaped example of a failing attempt:

```json
{
  "attempt_number": 1,
  "timestamp": "2026-07-05T14:32:09.512874",
  "score": 0.55,
  "passed": false,
  "per_topic_accuracy": {
    "overview": 0.7,
    "graph_api": 0.4
  },
  "gap_topics": ["graph_api"],
  "gap_summary": "The learner confuses conditional edges with plain edges and is unsure when add_conditional_edges routes versus when a normal edge always fires...",
  "wrong_questions": [
    {
      "topic_id": "graph_api",
      "question": "Which method wires a branch that depends on state?",
      "your_answer": "add_edge",
      "correct_answer": "add_conditional_edges"
    }
  ],
  "recommendations": [
    {
      "kind": "video",
      "title": "LangGraph Conditional Edges Explained",
      "url": "https://www.youtube.com/watch?v=abc123",
      "gap_topic_id": "graph_api",
      "why": "Walks through add_conditional_edges and the routing function step by step."
    },
    {
      "kind": "article",
      "title": "Routing in LangGraph StateGraphs",
      "url": "https://example.com/langgraph-routing",
      "gap_topic_id": "graph_api",
      "why": "Contrasts plain edges with conditional edges using a worked example."
    }
  ],
  "timer_enabled": true,
  "time_limit_minutes": 20,
  "duration_seconds": 1205,
  "timed_out": true
}
```

Note the persisted `wrong_questions` here carry no `explanation` (that field is
added only in the service's live results payload, not on disk). On a **passing**
attempt, `gap_topics` is `[]`, `gap_summary` is `""`, and `recommendations` is
`[]`. The four **timer** fields are always written: on an untimed attempt they
degrade to neutral nulls (`timer_enabled: false`, `time_limit_minutes: null`,
`duration_seconds: null`, `timed_out: false`).

---

## f) Design decisions

**Why LangGraph.** The quiz is a small state machine with a genuine branch
(pass vs. fail) and a genuine parallel step (two independent searches).
LangGraph makes that structure explicit and declarative: one node = one
function, the conditional edge is a one-line `add_conditional_edges`, and the
parallel fan-out/fan-in is just two edges plus a reducer. The compiled graph is
also introspectable — `main.py --graph` dumps the exact mermaid diagram used in
this document, so the picture can never drift from the code.

**Why the provider abstraction lives in one file.** `src/llm.py` is the *only*
module allowed to import `ChatAnthropic`/`ChatOpenAI`. Nodes call
`generate_structured` / `generate_text` / `get_llm` and never know which backend
answered. That single seam is what lets a `--provider openai` flag swap the whole
app's model without touching a single node, and it is the one place tests
monkeypatch to run offline. Provider selection has a clear precedence:
explicit arg / `set_provider()` override → `LLM_PROVIDER` env var →
`llm.provider` in `topics.yaml` → `anthropic` default.

**Why questions are stripped of answers before reaching the browser.**
`start_quiz` stashes the full state (with the answer key) server-side under a
uuid4 `session_id` and returns questions with `correct_index` and `explanation`
removed (`_public_question`). A browser devtools user therefore cannot read the
answers straight out of the response payload; the answer key is only revealed by
`submit_answers` once grading is done.

**Why a failed attempt always yields gaps (and never a bare "Recommended
videos" header).** `analyze_gaps` first applies the strict rule: any topic whose
per-topic accuracy is below the **60%** `gap_topic_threshold`, ranked worst-first
(ties broken by most questions missed). But a learner can fail overall — below
the **70%** `pass_threshold` — while every topic still sits *at or above* the 60%
gap line (e.g. two topics both at exactly 60%), which under the strict rule alone
produced an empty gap list, no search queries, and a study plan with empty
sections. So on a failed attempt (`passed is False`) the node guarantees a
non-empty result: if the strict set has fewer than `min(2, enabled topics)`
entries, it tops it up with the lowest-accuracy **relative weak spots** — topics
still below the pass bar (accuracy `< pass_threshold`) but not under the gap line,
so an *aced* topic is never recommended. Because a failing overall score
mathematically guarantees at least one topic below the pass bar, this pool is
always non-empty. When the fallback fires, `gap_summary` is framed as "relative
weak spots" so the downstream search queries are worded as reinforcement rather
than remediation. Defensively, if a search backend itself raises (missing key,
quota, network) the search node records a `search_errors` entry instead of
silently contributing zero items, and `present_recommendations` / the Streamlit
results page render a visible reason ("YouTube search failed: … — check
YOUTUBE_API_KEY") in place of the empty section.

**Why the timer is enforced in the service, not the UI.** The quiz timer is
config-driven (`quiz.timer` in topics.yaml — a backend-only switch with no UI
mirror), and its enforcement is the *server's* job, never the browser's.
`start_quiz` records an authoritative `started_at`/`deadline` (UTC) in the stored
session and hands the UI only a derived `timer` block ({enabled, minutes,
`deadline_utc_iso`, seconds_remaining}). The Streamlit countdown recomputes
remaining time from that server deadline every tick, so a page refresh or rerun
glitch can never *extend* the clock. `submit_answers` flags `timed_out` when
`now > deadline + grace_seconds`, and `auto_submit` (the clock-hit-zero path)
grades whatever answers exist and forces `timed_out=True`. Either way the quiz is
still graded — `None` answers count as wrong — and a timed-out fail runs the full
gap/recommendation flow (the analyze_gaps fallback guarantees gaps exist). The
clock is a `QuizService(now=...)` seam, so the timeout math is tested by
pinning/advancing a fake clock rather than sleeping. The CLI path
(`administer_test`) keeps it simple: it prints the limit up front and enforces
only at final submission (no live countdown).

**Why recommendations refresh on retake with zero extra logic.** Nothing in the
recommendation path is cached or keyed to a specific quiz. Each retake calls
`load_config`, which reads the *previous* attempt's `gap_topics` into
`previous_gaps`; `generate_quiz` biases ~40% of the new questions toward those
gaps; grading produces a *new* `gap_topics`; and the search nodes generate fresh
queries from that new gap set. Because gaps are recomputed every run and the
searches are pure functions of the current gaps, "refreshed recommendations" is
simply the natural output — there is no retake-specific branch.

**YouTube quota math.** A single `search.list` call on YouTube Data API v3 costs
**100 units**, and the free tier grants **10,000 units/day** — so ~**100
searches/day**. The recommendation flow writes 1–2 queries per gap topic and caps
at the 3 worst gaps (`_MAX_GAP_TOPICS`), i.e. at most ~6 YouTube searches
(~600 units) per failing attempt → roughly **16 failing attempts/day** before
the quota bites. Articles go through Tavily, which has its own separate quota, so
YouTube is the binding constraint on the recommendation path.

---

## g) Limitations & next steps

- **Sessions are in-memory.** `QuizService` holds live quiz state in a dict, so a
  server restart drops any un-submitted quiz. A persistent/session store would
  survive restarts and enable horizontal scaling.
- **No answer-time persistence per question.** The web UI accumulates answers in
  `st.session_state`; a browser refresh mid-quiz loses them. Persisting partial
  answers would make the quiz resumable.
- **Only two providers.** Adding Gemini (or any LangChain chat model) means one
  entry in `_PROVIDER_MODELS` / `_PROVIDER_KEY_VARS` and one `get_llm` branch —
  but the abstraction is currently hard-coded to exactly two.
- **YouTube quota ceiling.** ~16 failing attempts/day on the free tier; heavy use
  needs a paid quota, result caching, or a cheaper video-search backend.
- **Gap diagnosis is single-shot.** `analyze_gaps` asks Claude for one prose
  summary; it does not verify the diagnosis against the wrong answers or iterate.
- **No auth / multi-user isolation.** The attempts store is a shared local
  directory; a real deployment would need per-user attempt histories.
