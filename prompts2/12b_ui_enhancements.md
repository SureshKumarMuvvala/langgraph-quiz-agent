ORIENTATION (do this first): Read CLAUDE.md fully. Read app.py, src/ui_helpers.py, src/service.py, and tests/test_ui.py. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: UI restructure — two enhancements. Do NOT change QuizService, nodes, or the
graph; this is presentation-layer only.

1. COURSE PROGRESS becomes its own page.
   - Add "📚 Course progress" to the left sidebar navigation, alongside Home,
     History (and the quiz flow). Keep whichever nav mechanism app.py already
     uses (radio/buttons/tabs) — just add the entry consistently.
   - Move the ENTIRE progress panel (the "X of 18 topics completed" bar and the
     full checklist with ✅/⬜ per topic) from Home onto this new page.
   - Enhance the page slightly while you're there: group topics into
     "Completed" and "Not yet covered" sections (completed first), show the
     percentage next to the bar, and add a caption explaining that flags are
     flipped in topics.yaml as the course progresses (read-only in the UI).
   - Home becomes lean: app title + one-line description, a compact single-line
     summary like "📚 2/18 topics completed — quiz will cover: overview,
     graph_api" (topic ids only, comma-separated, as a caption), the latest
     score if any attempts exist, and a prominent "Start quiz" button. Nothing
     else.

2. LLM PROVIDER becomes a persistent sidebar setting.
   - Remove the provider radio from the Home/start flow.
   - In the sidebar, add a "⚙️ Settings" section (st.sidebar expander or a
     divider + selectbox — pick the cleaner fit with the existing sidebar):
     selectbox "LLM provider" with options anthropic / openai, a caption under
     it showing the resolved model name ("Claude Sonnet 4.6" / "GPT-4o mini").
   - Default value: resolve from the existing precedence (env LLM_PROVIDER,
     else topics.yaml llm.provider) via the functions in src/llm.py — do not
     duplicate that logic in the UI.
   - Persist the choice in st.session_state so it survives page switches, and
     pass it into QuizService.start_quiz exactly as the old radio did. Changing
     it mid-quiz must NOT affect the in-flight quiz — only the next start_quiz
     (add a small caption saying "applies to your next quiz" when a quiz is in
     progress).
   - If the selected provider's API key is missing, show a compact warning
     badge/caption right under the selectbox (reuse the friendly error text),
     but do not block navigation.

3. Tests — update tests/test_ui.py (AppTest, service mocked as before):
   - Home no longer renders the full topic checklist; it does render the
     compact summary and Start button.
   - The Course progress page renders all topics with correct completed
     grouping (drive from a temp topics.yaml with known flags).
   - Sidebar provider selectbox exists, defaults correctly, and the value ends
     up in the start_quiz call.
   - Keep/adjust existing UI tests; do not weaken non-UI tests.

4. Docs sync (they already exist from step 11):
   - docs/SITEMAP.md: add the Course progress screen (purpose, elements,
     service/config calls, session_state keys) and move the provider selector
     into a "Sidebar (global)" subsection; update the screen-flow mermaid
     diagram accordingly.
   - docs/DEMO_GUIDE.md: adjust the walkthrough beats (progress page is now the
     opening beat: "here's where I track the course"; provider switch is shown
     from the sidebar).
   - Only touch ARCHITECTURE.md if it mentions the Home layout.

5. CLAUDE.md: in the "## UI" section, note the nav structure (Home, Course
   progress, History + sidebar Settings with the global provider selector).

FINISH: `uv run pytest -q` fully green, and confirm `uv run python -c "import app"`
works. Print a 5-line summary of what moved where.
