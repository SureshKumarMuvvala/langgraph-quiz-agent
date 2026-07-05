ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/, especially src/service.py — the UI must talk ONLY to QuizService. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Build a simple, clean Streamlit web UI for the quiz.

1. `uv add streamlit`. Create app.py at repo root, plus src/ui_helpers.py for any
   pure logic (keep app.py thin so logic stays testable).

2. Pages/sections (use st.sidebar radio or st.tabs — keep it simple):

   A) HOME / START
      - Title "LangGraph Quiz Agent" + one-line description.
      - Course progress panel: read topics.yaml via src/config.py and show every
        topic with a ✅/⬜ completed indicator and a progress bar
        "X of 18 topics completed". (Read-only — flags are still flipped in the file.)
      - Provider selector: st.radio("LLM provider", ["anthropic", "openai"]) with
        captions "Claude Sonnet 4.6" / "GPT-4o mini".
      - "Start quiz" button -> spinner "Generating 20 questions..." ->
        QuizService.start_quiz(provider) -> store session_id + questions in
        st.session_state -> switch to the quiz view.

   B) QUIZ
      - Progress bar "Question K of 20" driven by how many have been answered.
      - Render questions one at a time: topic badge, question text
        (st.markdown; code_reading snippets inside st.code), st.radio with the 4
        options and index=None so nothing is pre-selected, Next / Previous buttons.
      - Answers accumulate in st.session_state; "Submit quiz" appears only when
        all 20 are answered; confirm with a warning if user tries to submit early.
      - On submit -> spinner "Grading and building your study plan..." ->
        QuizService.submit_answers(...) -> results view.

   C) RESULTS
      - Big score metric (st.metric) + PASSED/FAILED banner (st.success/st.error,
        threshold 70%).
      - Per-topic accuracy as a horizontal bar chart (st.bar_chart or simple
        st.progress rows), gap topics highlighted.
      - Expander "Review wrong answers": each wrong question with your answer,
        correct answer, explanation.
      - If failed: "🎬 Recommended videos" — 3 cards (title as a link, channel if
        available, the one-line why); "📄 Recommended articles" — 3 cards likewise.
        Use st.container(border=True) or columns for cards.
      - Buttons: "Retake quiz" (back to start, new session) and "View history".

   D) HISTORY
      - Table of attempts (number, date, score %, pass/fail, gap topics) from
        QuizService.history(), plus a st.line_chart of score over attempts.

3. States and errors: missing API key for the selected provider must surface as a
   friendly st.error naming the env var, not a stack trace. Wrap service calls
   accordingly.

4. tests/test_ui.py using streamlit.testing.v1.AppTest with QuizService mocked
   (monkeypatch it inside app import): app loads without exceptions; clicking
   start renders 20-question flow state; results view shows 3+3 recommendations
   for a failing mocked result. Keep these smoke-level — deep logic is already
   tested in the service tests. Put any non-trivial pure functions in
   src/ui_helpers.py and unit-test them directly.

5. Update CLAUDE.md ("## UI" section): Streamlit app at app.py, talks only to
   QuizService, run with `uv run streamlit run app.py`.

FINISH: `uv run pytest -q` fully green. Also run
`uv run python -c "import app"` (or an AppTest smoke) to prove the app imports cleanly.
