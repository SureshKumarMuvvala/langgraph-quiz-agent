ORIENTATION (do this first): Read CLAUDE.md fully. Skim src/ and tests/ — phase 1 (config, quiz generation, grading, recommendations, graph, persistence) is complete. Run `uv run pytest -q`; fix any failures before new work. Fresh session — code and tests are ground truth.

TASK: Make the LLM provider selectable — Anthropic Claude (claude-sonnet-4-6) OR OpenAI (gpt-4o-mini) — without touching any node code.

1. Add dependency: `uv add langchain-openai`. Add OPENAI_API_KEY= to .env.example.

2. Refactor src/llm.py into a provider-agnostic layer. Public API stays EXACTLY the
   same (generate_structured, generate_text and get_llm signatures unchanged) so no
   node file needs edits. Internally:
   - `resolve_provider() -> str` with precedence (highest wins):
       a) explicit argument / runtime override set via `set_provider(name)`
       b) env var LLM_PROVIDER
       c) `llm.provider` key in topics.yaml (add this block, default "anthropic")
       d) fallback "anthropic"
     Valid values: "anthropic", "openai". Anything else -> ValueError listing valid options.
   - `get_llm()` returns ChatAnthropic(model="claude-sonnet-4-6") or
     ChatOpenAI(model="gpt-4o-mini") accordingly, temperature 0.7 for both.
   - Missing API key for the SELECTED provider -> RuntimeError naming the exact env
     var to set (do NOT require both keys — only the selected provider's key).
   - Both providers must go through `.with_structured_output(schema)` in
     generate_structured; add a note in a docstring that this works for both
     because LangChain normalizes tool-calling.

3. Add the config block to topics.yaml at repo root:
   llm:
     provider: anthropic   # anthropic | openai
   and make src/config.py validate it (unknown provider -> ValueError).

4. main.py: add `--provider {anthropic,openai}` CLI flag that calls set_provider()
   before the graph runs. Print one line at startup: "LLM provider: <name> (<model>)".

5. Update CLAUDE.md: append a short "## LLM providers" section documenting the
   precedence chain, the two models, and the rule that nodes must NEVER import
   ChatAnthropic/ChatOpenAI directly — only src/llm.py may.

6. tests/test_providers.py (offline, monkeypatch env + config):
   - precedence: runtime override beats env var beats yaml beats default.
   - invalid provider raises ValueError.
   - selected=openai with OPENAI_API_KEY unset raises RuntimeError naming OPENAI_API_KEY;
     ANTHROPIC_API_KEY being unset must NOT matter in that case (and vice versa).
   - get_llm returns the correct class per provider (patch the classes; no network).
   - grep-style guard test: no file under src/nodes/ contains "ChatAnthropic" or "ChatOpenAI".

FINISH: `uv run pytest -q` fully green.
