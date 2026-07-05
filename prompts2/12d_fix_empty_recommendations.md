ORIENTATION (do this first): Read CLAUDE.md fully. Read src/nodes/analyze_gaps.py, src/nodes/search_youtube.py, src/nodes/search_articles.py, src/service.py, app.py, and the tests covering them. Run `uv run pytest -q`; note results. Fresh session — code and tests are ground truth.

BUG REPORT: User failed a quiz at 60% overall with BOTH enabled topics at exactly
60% per-topic accuracy. The results page rendered "Recommended videos" and
"Recommended articles" headers with NO items. Root cause hypothesis: gap_topics
uses strict `accuracy < gap_topic_threshold` (0.60), so at exactly 0.60 no topic
qualifies -> empty gap list -> no search queries -> empty recommendations, even
though the attempt FAILED.

TASK:

1. CONFIRM the diagnosis: write a failing test first — a 20-question run where
   overall score is below pass_threshold but every topic's accuracy is exactly at
   (or above) gap_topic_threshold — and assert the CURRENT behavior produces
   empty recommendations. Then fix, and flip the assertion.

2. FIX in analyze_gaps (design, not a band-aid):
   - Rule: if passed is False, gap_topics must NEVER be empty.
   - Primary rule unchanged: topics with accuracy < gap_topic_threshold, ranked
     worst-first.
   - Fallback: if that set is empty (or has fewer than 2 topics) on a FAILED
     attempt, fill up to min(2, number of enabled topics) with the
     lowest-accuracy remaining topics (tie-break: most questions missed, then
     topic order). Mention in gap_summary that these are "relative weak spots"
     rather than below-threshold gaps, so the LLM writes appropriately framed
     queries.
   - Passed attempts keep current behavior (no gaps, no recommendations).

3. FIX silent failures in the search nodes (defense in depth):
   - If youtube_search or article_search raises (bad key, quota, network), do
     NOT let the node silently contribute zero items: catch, log a clear
     one-line warning (topic + exception class + message), and record the
     failure into state, e.g. append {"kind": "error", "source": "youtube",
     "message": ...} OR use a separate state key search_errors with an
     operator.add reducer — choose the cleaner option given the existing state.
   - Results/UI: if recommendations of a kind are empty, render a visible
     st.info explaining WHY when a search_error exists ("YouTube search failed:
     <reason> — check YOUTUBE_API_KEY") or a generic "No recommendations could
     be generated for this attempt" otherwise. NEVER render a bare section
     header over nothing. Same principle for the CLI presenter.

4. TESTS (offline, mocks as usual):
   - The flipped test from step 1: failed-at-threshold attempt now yields
     non-empty gap_topics (the 2 weakest) and 3+3 recommendations.
   - Exactly-one-topic-enabled failed attempt: fallback yields that 1 topic.
   - Passed attempt still yields no gaps/recommendations (regression).
   - youtube_search raising -> videos empty BUT search_errors populated, and
     articles still returned (isolation between the parallel nodes); AppTest
     asserts the st.info/warning text renders instead of an empty section.

5. Docs: update the gap-analysis description in docs/ARCHITECTURE.md (one
   paragraph: threshold rule + failed-attempt fallback) and add a row to the
   DEMO_GUIDE Q&A: "what if someone fails but no topic is under the threshold?"

FINISH: `uv run pytest -q` fully green. Summary: confirmed root cause, the
fallback rule implemented, and how search failures now surface.
