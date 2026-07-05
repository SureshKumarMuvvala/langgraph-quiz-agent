"""Tests for the provider-agnostic LLM layer (src/llm.py).

Everything here is offline: no network, no real API keys. Provider resolution is
exercised by monkeypatching the environment, the yaml reader, and the runtime
override; get_llm is exercised by patching the ChatAnthropic/ChatOpenAI classes.
A grep-style guard asserts no node imports the chat classes directly.
"""

from pathlib import Path

import pytest

from src import llm

REPO_ROOT = Path(__file__).resolve().parents[1]
NODES_DIR = REPO_ROOT / "src" / "nodes"


@pytest.fixture(autouse=True)
def _clean_provider_state(monkeypatch):
    """Reset the runtime override and env between tests; no real .env loading."""
    llm.set_provider(None)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    # get_llm loads .env for real keys — stub it so tests control os.environ only.
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: None)
    yield
    llm.set_provider(None)


# --- resolve_provider precedence ------------------------------------------

def test_default_is_anthropic(monkeypatch):
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: None)
    assert llm.resolve_provider() == "anthropic"


def test_yaml_beats_default(monkeypatch):
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: "openai")
    assert llm.resolve_provider() == "openai"


def test_env_beats_yaml(monkeypatch):
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: "anthropic")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    assert llm.resolve_provider() == "openai"


def test_override_beats_env(monkeypatch):
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: "anthropic")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    llm.set_provider("anthropic")
    assert llm.resolve_provider() == "anthropic"


def test_explicit_argument_beats_everything(monkeypatch):
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: "anthropic")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    llm.set_provider("anthropic")
    assert llm.resolve_provider("openai") == "openai"


def test_full_precedence_chain(monkeypatch):
    """override > env > yaml > default, peeled back one layer at a time."""
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: "openai")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    llm.set_provider("openai")
    assert llm.resolve_provider() == "openai"  # override wins

    llm.set_provider(None)
    assert llm.resolve_provider() == "anthropic"  # env wins

    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert llm.resolve_provider() == "openai"  # yaml wins

    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: None)
    assert llm.resolve_provider() == "anthropic"  # default


# --- invalid provider -----------------------------------------------------

def test_invalid_explicit_provider_raises():
    with pytest.raises(ValueError, match="anthropic, openai"):
        llm.resolve_provider("gemini")


def test_invalid_env_provider_raises(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "bogus")
    with pytest.raises(ValueError, match="anthropic, openai"):
        llm.resolve_provider()


def test_set_provider_rejects_invalid():
    with pytest.raises(ValueError, match="anthropic, openai"):
        llm.set_provider("llama")


# --- missing API key names only the SELECTED provider's var ----------------

def test_openai_selected_missing_key_raises_naming_openai(monkeypatch):
    """openai selected + OPENAI_API_KEY unset -> RuntimeError naming it;
    ANTHROPIC_API_KEY being unset must NOT matter."""
    llm.set_provider("openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY") as exc:
        llm.get_llm()
    assert "ANTHROPIC_API_KEY" not in str(exc.value)


def test_anthropic_selected_missing_key_raises_naming_anthropic(monkeypatch):
    """anthropic selected + ANTHROPIC_API_KEY unset -> RuntimeError naming it;
    OPENAI_API_KEY being unset must NOT matter."""
    llm.set_provider("anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY") as exc:
        llm.get_llm()
    assert "OPENAI_API_KEY" not in str(exc.value)


def test_openai_selected_ignores_anthropic_key(monkeypatch):
    """With openai selected and only OPENAI_API_KEY set, get_llm must succeed
    even though ANTHROPIC_API_KEY is unset."""
    llm.set_provider("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    monkeypatch.setattr(llm, "ChatOpenAI", FakeChatOpenAI)
    model = llm.get_llm()
    assert isinstance(model, FakeChatOpenAI)


# --- get_llm returns the correct class per provider ------------------------

class _FakeAnthropic:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class _FakeOpenAI:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


def test_get_llm_anthropic_class_and_model(monkeypatch):
    llm.set_provider("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "ChatAnthropic", _FakeAnthropic)
    monkeypatch.setattr(llm, "ChatOpenAI", _FakeOpenAI)

    model = llm.get_llm()
    assert isinstance(model, _FakeAnthropic)
    assert model.kwargs["model"] == "claude-sonnet-4-6"
    assert model.kwargs["temperature"] == 0.7


def test_get_llm_openai_class_and_model(monkeypatch):
    llm.set_provider("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "ChatAnthropic", _FakeAnthropic)
    monkeypatch.setattr(llm, "ChatOpenAI", _FakeOpenAI)

    model = llm.get_llm()
    assert isinstance(model, _FakeOpenAI)
    assert model.kwargs["model"] == "gpt-4o-mini"
    assert model.kwargs["temperature"] == 0.7


def test_provider_model_maps_names(monkeypatch):
    monkeypatch.setattr(llm, "_provider_from_yaml", lambda *a, **k: None)
    assert llm.provider_model("anthropic") == "claude-sonnet-4-6"
    assert llm.provider_model("openai") == "gpt-4o-mini"


# --- config.py validates the llm block ------------------------------------

def test_config_rejects_unknown_provider(tmp_path):
    import yaml

    from src.config import load_config

    config = {
        "llm": {"provider": "gemini"},
        "quiz": {
            "num_questions": 20,
            "pass_threshold": 0.70,
            "gap_topic_threshold": 0.60,
            "retake_gap_bias": 0.40,
            "num_videos": 3,
            "num_articles": 3,
        },
        "topics": [{"id": "overview", "name": "Overview", "completed": True}],
    }
    path = tmp_path / "topics.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        load_config(str(path))


def test_real_topics_yaml_llm_block_valid():
    """The repo's topics.yaml carries a valid llm.provider so load_config passes."""
    from src.config import load_config

    config = load_config(str(REPO_ROOT / "topics.yaml"))
    assert config["llm"]["provider"] in llm.VALID_PROVIDERS


# --- guard: nodes never import the chat classes directly -------------------

def test_no_node_imports_chat_classes():
    offenders = []
    for path in NODES_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "ChatAnthropic" in text or "ChatOpenAI" in text:
            offenders.append(path.name)
    assert not offenders, (
        f"nodes must use src.llm only, not import chat classes: {offenders}"
    )
