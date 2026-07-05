ORIENTATION (do this first): Read CLAUDE.md fully. Read src/graph.py, src/service.py, app.py, and one attempt JSON if present — the docs you write must describe the REAL code, not a generic template. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Produce demo-ready documentation in docs/. Everything in Markdown with
Mermaid diagrams (GitHub/VS Code render them natively). Accuracy rule: every
node name, file path, state key, and threshold mentioned must match the code —
verify by reading the source, and where possible generate from it.

1. docs/ARCHITECTURE.md — the centerpiece. Sections:
   a) One-paragraph elevator pitch of the system.
   b) SYSTEM CONTEXT diagram (mermaid flowchart): actors and systems — Learner,
      Streamlit UI, CLI, QuizService, LangGraph graph, LLM providers (Anthropic /
      OpenAI behind src/llm.py), YouTube Data API v3, Tavily, topics.yaml,
      attempts/ store.
   c) LANGGRAPH FLOW diagram: start from the REAL output of
      `uv run python main.py --graph` (run it, paste, then beautify) — nodes,
      conditional 70% branch, the parallel fan-out to search_youtube /
      search_articles and fan-in via the operator.add reducer. Annotate the
      reducer explicitly; it is the key demo talking point.
   d) SEQUENCE diagram (mermaid sequenceDiagram) of a FAILING attempt through the
      UI: Learner -> Streamlit -> QuizService.start_quiz -> generate_quiz (LLM) ->
      questions back -> answers -> submit_answers -> grade -> analyze_gaps (LLM) ->
      parallel YouTube + Tavily -> LLM re-rank -> results + 3/3 recommendations ->
      save_attempt.
   e) DATA & STATE: QuizState fields table (name, type, written-by, read-by);
      topics.yaml schema; attempt_N.json schema with a real-shaped example.
   f) DESIGN DECISIONS (short, honest paragraphs): why LangGraph; why the
      provider abstraction lives in one file; why questions are stripped of
      answers before reaching the browser; why recommendations refresh on retake
      with zero extra logic; quota math for YouTube (100 units/search, 10k/day).
   g) LIMITATIONS & NEXT STEPS (5-6 bullets max).

2. docs/SITEMAP.md — the UI map. A mermaid flowchart of screens and transitions:
   Home/Start -> Quiz (loop over 20 questions) -> Results -> (Retake -> Home |
   History), History <-> Home. Below the diagram, one subsection PER SCREEN:
   purpose, every visible element (progress panel, provider selector, question
   card, score metric, recommendation cards...), which QuizService call powers it,
   what state it reads/writes in st.session_state, and error states shown
   (missing API key, unanswered questions). Detailed enough that someone could
   rebuild the UI from this document alone.

3. docs/DEMO_GUIDE.md — a 5-7 minute demo script for presenting to a mentor:
   - 30-second setup checklist (keys in .env, which provider to pick live).
   - Beat-by-beat walkthrough: flip a topic flag live -> start quiz -> answer
     (deliberately fail ~55%) -> show gap analysis -> show the 3 videos + 3
     articles and read one "why" aloud -> retake to show refreshed
     recommendations -> show --history trend.
   - "Talking points" box per beat: the one technical sentence to say (reducer,
     conditional edge, provider swap, structured output).
   - Q&A prep: 6 likely mentor questions with crisp answers (e.g. "what happens
     if both search nodes write recommendations at once?", "how do you stop the
     browser user from seeing answers?", "what changes to add Gemini?").

4. Update README.md: link the three docs, add the "run the UI" command, and embed
   the system-context mermaid diagram near the top.

FINISH: `uv run pytest -q` fully green. Verify every mermaid block is
syntactically valid (no stray parentheses in node labels — quote labels
containing special characters).
