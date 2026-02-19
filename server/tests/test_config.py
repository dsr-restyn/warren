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
    assert s.db_path == "warren.db"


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
