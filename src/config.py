"""Config loading and validation for topics.yaml.

`load_config` parses topics.yaml, validates the `quiz` block (thresholds,
counts) and every topic entry (id/name/completed), and raises ValueError with a
helpful message on any violation. `enabled_topics` filters to the topics the
user has flagged `completed: true`.

API keys live in .env and are loaded elsewhere (src/llm.py, search clients);
this module only concerns itself with the YAML quiz configuration.
"""

from pathlib import Path

import yaml

# Keys the `quiz` block must define, split by the type/range they must satisfy.
# Counts are positive integers; ratios are floats in the closed interval [0, 1].
_COUNT_KEYS = ("num_questions", "num_videos", "num_articles")
_RATIO_KEYS = ("pass_threshold", "gap_topic_threshold", "retake_gap_bias")

# Providers the optional `llm` block may select. Mirrors src.llm.VALID_PROVIDERS;
# kept as a literal here so config validation stays independent of the LLM layer.
_VALID_PROVIDERS = ("anthropic", "openai")


def load_config(path: str = "topics.yaml") -> dict:
    """Parse and validate topics.yaml, returning the raw config dict.

    Raises:
        ValueError: if the file is missing, unparseable, or its structure /
            types / ranges violate the project rules.
    """
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"Config file not found: {path}")

    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Could not parse YAML in {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError(f"Config in {path} must be a mapping at the top level.")

    _validate_quiz_block(raw.get("quiz"))
    _validate_timer_block(raw["quiz"].get("timer"))
    _validate_topics(raw.get("topics"))
    _validate_llm_block(raw.get("llm"))
    return raw


def _validate_llm_block(llm: object) -> None:
    """Validate the optional `llm` block: provider must be a known provider.

    The block is optional (provider resolution defaults to "anthropic"), but if
    present its `provider` must be one of the supported values.

    Raises:
        ValueError: if `llm` is not a mapping or names an unknown provider.
    """
    if llm is None:
        return
    if not isinstance(llm, dict):
        raise ValueError("Config 'llm' block must be a mapping.")

    provider = llm.get("provider")
    if provider is None:
        return
    if provider not in _VALID_PROVIDERS:
        raise ValueError(
            f"Unknown LLM provider {provider!r} in 'llm' block; valid options: "
            f"{', '.join(_VALID_PROVIDERS)}."
        )


def _validate_timer_block(timer: object) -> None:
    """Validate the optional `quiz.timer` block.

    The block is optional — its absence means the quiz is untimed and every
    downstream path keeps exactly its pre-timer behavior. When present it must
    be a mapping with:
      - enabled: bool
      - minutes: positive int (total time for the whole quiz)
      - grace_seconds: non-negative int (network/rerun slack before "late")

    Raises:
        ValueError: if any field is missing or has the wrong type/range.
    """
    if timer is None:
        return
    if not isinstance(timer, dict):
        raise ValueError("quiz.timer must be a mapping.")

    enabled = timer.get("enabled")
    if not isinstance(enabled, bool):
        raise ValueError(f"quiz.timer.enabled must be a boolean, got {enabled!r}.")

    minutes = timer.get("minutes")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1:
        raise ValueError(
            f"quiz.timer.minutes must be a positive integer, got {minutes!r}."
        )

    grace = timer.get("grace_seconds")
    if isinstance(grace, bool) or not isinstance(grace, int) or grace < 0:
        raise ValueError(
            f"quiz.timer.grace_seconds must be a non-negative integer, "
            f"got {grace!r}."
        )


def timer_settings(config: dict) -> dict:
    """Normalize the quiz.timer block into a flat, always-present settings dict.

    Returns ``{"enabled": bool, "minutes": int, "grace_seconds": int}``. When the
    timer block is absent or ``enabled: false`` the result is
    ``{"enabled": False, "minutes": 0, "grace_seconds": 0}`` so callers can treat
    "disabled" and "no block" identically — the single backend switch for the
    whole timer feature.
    """
    timer = (config.get("quiz") or {}).get("timer")
    if not isinstance(timer, dict) or not timer.get("enabled"):
        return {"enabled": False, "minutes": 0, "grace_seconds": 0}
    return {
        "enabled": True,
        "minutes": int(timer["minutes"]),
        "grace_seconds": int(timer.get("grace_seconds", 0)),
    }


def _validate_quiz_block(quiz: object) -> None:
    """Ensure the `quiz` block exists and every setting has a sane type/range."""
    if not isinstance(quiz, dict):
        raise ValueError("Config must contain a 'quiz' mapping block.")

    for key in _COUNT_KEYS:
        if key not in quiz:
            raise ValueError(f"quiz block is missing required key '{key}'.")
        value = quiz[key]
        # bool is a subclass of int; reject it explicitly so True/False can't
        # masquerade as a count.
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(
                f"quiz.{key} must be a positive integer, got {value!r}."
            )

    for key in _RATIO_KEYS:
        if key not in quiz:
            raise ValueError(f"quiz block is missing required key '{key}'.")
        value = quiz[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(
                f"quiz.{key} must be a number in [0.0, 1.0], got {value!r}."
            )
        if not 0.0 <= value <= 1.0:
            raise ValueError(
                f"quiz.{key} must be within [0.0, 1.0], got {value!r}."
            )


def _validate_topics(topics: object) -> None:
    """Ensure `topics` is a non-empty list of {id, name, completed} entries."""
    if not isinstance(topics, list) or not topics:
        raise ValueError("Config must contain a non-empty 'topics' list.")

    seen_ids: set[str] = set()
    for i, topic in enumerate(topics):
        if not isinstance(topic, dict):
            raise ValueError(f"topics[{i}] must be a mapping, got {topic!r}.")

        topic_id = topic.get("id")
        if not isinstance(topic_id, str) or not topic_id:
            raise ValueError(f"topics[{i}].id must be a non-empty string.")
        if topic_id in seen_ids:
            raise ValueError(f"Duplicate topic id '{topic_id}'.")
        seen_ids.add(topic_id)

        name = topic.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError(f"topic '{topic_id}' must have a non-empty 'name'.")

        completed = topic.get("completed")
        if not isinstance(completed, bool):
            raise ValueError(
                f"topic '{topic_id}' must have a boolean 'completed', "
                f"got {completed!r}."
            )


def enabled_topics(config: dict) -> list[dict]:
    """Return only the topics flagged completed=True.

    Raises:
        ValueError: if no topic is marked completed (nothing to quiz on).
    """
    enabled = [t for t in config["topics"] if t.get("completed") is True]
    if not enabled:
        raise ValueError(
            "No topics marked completed=true in topics.yaml — "
            "flip at least one topic to completed: true to take the quiz."
        )
    return enabled
