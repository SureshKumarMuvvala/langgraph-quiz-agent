"""Tests for src/config.py and the load_config node.

Covers YAML parsing/validation, the enabled_topics filter, and the node's
attempt-numbering + previous_gaps logic. All filesystem access is pointed at a
tmp_path so tests never touch the repo's real attempts/ directory.
"""

import json
from pathlib import Path

import pytest
import yaml

from src.config import enabled_topics, load_config, timer_settings
from src.nodes.load_config import (
    latest_attempt_number,
    load_config_node,
    previous_gaps,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_TOPICS = REPO_ROOT / "topics.yaml"


def _base_config() -> dict:
    """A minimal, valid config dict usable as a starting point for edits."""
    return {
        "quiz": {
            "num_questions": 20,
            "pass_threshold": 0.70,
            "gap_topic_threshold": 0.60,
            "retake_gap_bias": 0.40,
            "num_videos": 3,
            "num_articles": 3,
        },
        "topics": [
            {"id": "overview", "name": "Overview", "completed": True},
            {"id": "graph_api", "name": "Graph API", "completed": False},
        ],
    }


def _write_yaml(tmp_path: Path, config: dict) -> str:
    path = tmp_path / "topics.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return str(path)


# --- happy path -----------------------------------------------------------

def test_load_real_topics_yaml_parses():
    config = load_config(str(REAL_TOPICS))
    assert config["quiz"]["num_questions"] == 20
    enabled = enabled_topics(config)
    ids = {t["id"] for t in enabled}
    assert ids == {"overview", "graph_api"}


def test_flipping_completed_flag_changes_enabled_topics(tmp_path):
    config = _base_config()
    assert {t["id"] for t in enabled_topics(load_config(_write_yaml(tmp_path, config)))} == {
        "overview"
    }

    config["topics"][1]["completed"] = True
    path = _write_yaml(tmp_path, config)
    assert {t["id"] for t in enabled_topics(load_config(path))} == {
        "overview",
        "graph_api",
    }


# --- validation errors ----------------------------------------------------

def test_empty_enabled_list_raises(tmp_path):
    config = _base_config()
    for topic in config["topics"]:
        topic["completed"] = False
    config_dict = load_config(_write_yaml(tmp_path, config))
    with pytest.raises(ValueError, match="No topics marked completed"):
        enabled_topics(config_dict)


def test_malformed_quiz_block_missing_key_raises(tmp_path):
    config = _base_config()
    del config["quiz"]["pass_threshold"]
    with pytest.raises(ValueError, match="pass_threshold"):
        load_config(_write_yaml(tmp_path, config))


def test_quiz_threshold_out_of_range_raises(tmp_path):
    config = _base_config()
    config["quiz"]["pass_threshold"] = 1.5
    with pytest.raises(ValueError, match=r"\[0.0, 1.0\]"):
        load_config(_write_yaml(tmp_path, config))


def test_num_questions_must_be_positive_int(tmp_path):
    config = _base_config()
    config["quiz"]["num_questions"] = 0
    with pytest.raises(ValueError, match="positive integer"):
        load_config(_write_yaml(tmp_path, config))


def test_missing_quiz_block_raises(tmp_path):
    config = _base_config()
    del config["quiz"]
    with pytest.raises(ValueError, match="quiz"):
        load_config(_write_yaml(tmp_path, config))


def test_duplicate_topic_id_raises(tmp_path):
    config = _base_config()
    config["topics"][1]["id"] = "overview"
    with pytest.raises(ValueError, match="Duplicate topic id"):
        load_config(_write_yaml(tmp_path, config))


def test_topic_missing_completed_raises(tmp_path):
    config = _base_config()
    del config["topics"][0]["completed"]
    with pytest.raises(ValueError, match="completed"):
        load_config(_write_yaml(tmp_path, config))


def test_missing_file_raises():
    with pytest.raises(ValueError, match="not found"):
        load_config("does-not-exist.yaml")


# --- timer block ----------------------------------------------------------

def test_no_timer_block_means_disabled(tmp_path):
    """Absent timer block validates fine and normalizes to disabled."""
    config = load_config(_write_yaml(tmp_path, _base_config()))
    assert "timer" not in config["quiz"]
    assert timer_settings(config) == {
        "enabled": False,
        "minutes": 0,
        "grace_seconds": 0,
    }


def test_valid_timer_block_parses_and_normalizes(tmp_path):
    config = _base_config()
    config["quiz"]["timer"] = {"enabled": True, "minutes": 20, "grace_seconds": 15}
    loaded = load_config(_write_yaml(tmp_path, config))
    assert timer_settings(loaded) == {
        "enabled": True,
        "minutes": 20,
        "grace_seconds": 15,
    }


def test_disabled_timer_normalizes_to_disabled_even_with_values(tmp_path):
    """enabled:false is the single off switch regardless of the other fields."""
    config = _base_config()
    config["quiz"]["timer"] = {"enabled": False, "minutes": 5, "grace_seconds": 3}
    loaded = load_config(_write_yaml(tmp_path, config))
    assert timer_settings(loaded) == {
        "enabled": False,
        "minutes": 0,
        "grace_seconds": 0,
    }


def test_timer_enabled_must_be_bool(tmp_path):
    config = _base_config()
    config["quiz"]["timer"] = {"enabled": "yes", "minutes": 20, "grace_seconds": 15}
    with pytest.raises(ValueError, match="enabled must be a boolean"):
        load_config(_write_yaml(tmp_path, config))


def test_timer_minutes_must_be_positive_int(tmp_path):
    config = _base_config()
    config["quiz"]["timer"] = {"enabled": True, "minutes": 0, "grace_seconds": 15}
    with pytest.raises(ValueError, match="minutes must be a positive integer"):
        load_config(_write_yaml(tmp_path, config))


def test_timer_minutes_rejects_bool(tmp_path):
    config = _base_config()
    config["quiz"]["timer"] = {"enabled": True, "minutes": True, "grace_seconds": 15}
    with pytest.raises(ValueError, match="minutes must be a positive integer"):
        load_config(_write_yaml(tmp_path, config))


def test_timer_grace_seconds_must_be_non_negative_int(tmp_path):
    config = _base_config()
    config["quiz"]["timer"] = {"enabled": True, "minutes": 20, "grace_seconds": -1}
    with pytest.raises(ValueError, match="grace_seconds must be a non-negative"):
        load_config(_write_yaml(tmp_path, config))


def test_real_topics_yaml_has_valid_timer():
    """The shipped topics.yaml carries a valid, enabled timer block."""
    config = load_config(str(REAL_TOPICS))
    settings = timer_settings(config)
    assert settings["enabled"] is True
    assert settings["minutes"] == 20
    assert settings["grace_seconds"] == 15


# --- attempt numbering & previous_gaps ------------------------------------

def _write_attempt(attempts_dir: Path, n: int, gap_topics: list[str]) -> None:
    attempts_dir.mkdir(exist_ok=True)
    payload = {"score": 0.5, "gap_topics": gap_topics}
    (attempts_dir / f"attempt_{n}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_attempt_number_empty_dir_is_one(tmp_path):
    attempts = tmp_path / "attempts"
    attempts.mkdir()
    assert latest_attempt_number(str(attempts)) == 0
    assert previous_gaps(str(attempts)) == []


def test_attempt_number_missing_dir_is_zero(tmp_path):
    assert latest_attempt_number(str(tmp_path / "nope")) == 0
    assert previous_gaps(str(tmp_path / "nope")) == []


def test_attempt_numbering_and_previous_gaps(tmp_path):
    attempts = tmp_path / "attempts"
    _write_attempt(attempts, 1, ["overview"])
    _write_attempt(attempts, 2, ["graph_api", "tools"])

    assert latest_attempt_number(str(attempts)) == 2
    # previous_gaps come from the most recent attempt (attempt_2.json).
    assert previous_gaps(str(attempts)) == ["graph_api", "tools"]


def test_load_config_node_wires_everything(tmp_path):
    config_path = _write_yaml(tmp_path, _base_config())
    attempts = tmp_path / "attempts"
    _write_attempt(attempts, 1, ["overview"])
    _write_attempt(attempts, 2, ["graph_api", "tools"])

    result = load_config_node(
        {}, config_path=config_path, attempts_dir=str(attempts)
    )

    assert result["attempt_number"] == 3
    assert result["previous_gaps"] == ["graph_api", "tools"]
    assert {t["id"] for t in result["enabled_topics"]} == {"overview"}


def test_load_config_node_first_run_no_attempts(tmp_path):
    config_path = _write_yaml(tmp_path, _base_config())
    result = load_config_node(
        {}, config_path=config_path, attempts_dir=str(tmp_path / "attempts")
    )
    assert result["attempt_number"] == 1
    assert result["previous_gaps"] == []
