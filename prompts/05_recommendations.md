ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Implement the recommendation pipeline (two parallel search nodes + presentation).

1. src/search_clients.py (the ONLY place external search APIs are touched, so tests
   mock exactly two functions):
   - `youtube_search(query: str, max_results: int = 5) -> list[dict]` using
     YouTube Data API v3 (googleapiclient.discovery.build with YOUTUBE_API_KEY):
     search.list with type=video, order=relevance, videoDuration=medium,
     publishedAfter = two years before today. Return dicts with title, url
     (https://www.youtube.com/watch?v=ID), channel, published_at.
   - `article_search(query: str, max_results: int = 5) -> list[dict]` using
     TavilyClient. Return dicts with title, url, snippet.
   - Both raise a clear RuntimeError naming the missing env var if the key is absent.

2. src/nodes/search_youtube.py and src/nodes/search_articles.py — each:
   - Take the top gap topics (up to 3) + gap_summary; ask the LLM (via src/llm.py)
     to write 1-2 tight search queries per gap topic. Queries must be specific,
     e.g. "LangGraph interrupt resume Command tutorial", NOT "LangGraph tutorial".
   - Run the searches through search_clients, merge, dedupe by URL.
   - Ask the LLM to pick the best num_videos (or num_articles) from the candidates,
     each mapped to a gap_topic_id with a one-line "why" tied to the learner's
     specific gap. Return {"recommendations": [Recommendation(...).model_dump(), ...]}
     with kind="video" / kind="article" respectively.
   - IMPORTANT: these two nodes will run in PARALLEL in the graph; they must only
     APPEND to the recommendations key (the reducer handles merging) and must not
     write any other shared key.

3. src/nodes/present_recommendations.py — print a clean block:
   "📉 Score below 70% — targeted study plan", gap topics listed, then
   "🎬 Videos" (3 items: title, url, why) and "📄 Articles" (3 items: same).

4. src/nodes/congratulate.py — trivial node printing a pass message with score
   and a note that recommendations were skipped.

5. Tests (offline; mock search_clients functions and the LLM):
   - dedupe: overlapping URLs across queries collapse before ranking.
   - exactly 3 videos / 3 articles returned with kind set correctly.
   - each recommendation's gap_topic_id is one of the gap topics.
   - missing env var raises the clear RuntimeError (monkeypatch env).

FINISH: `uv run pytest -q` fully green.
