"""Tests for warren config loading."""

import pytest
import yaml


def test_default_settings():
    """Settings loads with defaults when no env vars set."""
    from warren.config import Settings

    s = Settings(anthropic_api_key="sk-test")
    assert s.host == "0.0.0.0"
    assert s.port == 4030
    assert s.claude_bin == "claude"
    assert s.db == "warren.db"


def test_repo_config_from_yaml(tmp_path):
    """Repos loaded from YAML config file."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"agora": {"path": "/home/user/agora"}},
        "max_concurrent_sessions": 2,
    }))

    config = load_config(str(config_file))
    assert "agora" in config.repos
    assert config.repos["agora"].path == "/home/user/agora"
    assert config.max_concurrent_sessions == 2


def test_missing_config_file_raises():
    """Missing config file raises FileNotFoundError."""
    from warren.config import load_config

    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/config.yaml")


def test_repo_config_validates_path_exists(tmp_path):
    """Repo paths are stored as-is (validated at startup, not load time)."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/nonexistent/path"}},
    }))

    config = load_config(str(config_file))
    assert config.repos["test"].path == "/nonexistent/path"


def test_config_with_commands(tmp_path):
    """Commands section parsed from YAML config."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
        "commands": {
            "actions": [
                {"label": "RUN TESTS", "prompt": "run the test suite"},
            ],
            "templates": [
                {"label": "FIX BUG", "prompt": "fix the bug in {description}"},
            ],
        },
    }))

    config = load_config(str(config_file))
    assert len(config.commands.actions) == 1
    assert config.commands.actions[0].label == "RUN TESTS"
    assert config.commands.actions[0].prompt == "run the test suite"
    assert len(config.commands.templates) == 1
    assert "{description}" in config.commands.templates[0].prompt


def test_config_without_commands(tmp_path):
    """Commands section is optional — defaults to empty."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
    }))

    config = load_config(str(config_file))
    assert config.commands.actions == []
    assert config.commands.templates == []
