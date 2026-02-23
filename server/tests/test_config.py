"""Tests for warren config loading."""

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


def test_missing_config_file_returns_defaults():
    """Missing config file returns default WarrenConfig."""
    from warren.config import load_config

    config = load_config("/nonexistent/config.yaml")
    assert config.repos == {}
    assert config.max_concurrent_sessions == 4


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


def test_save_commands_writes_yaml_and_preserves_other_data(tmp_path):
    """save_commands() updates commands in YAML and preserves other fields."""
    from warren.config import CommandsConfig, save_commands

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
        "max_concurrent_sessions": 8,
        "commands": {
            "actions": [{"label": "OLD", "prompt": "old action"}],
            "templates": [],
        },
    }))

    new_commands = CommandsConfig(
        actions=[{"label": "NEW ACTION", "prompt": "do something new"}],
        templates=[{"label": "NEW TPL", "prompt": "template {x}"}],
    )
    save_commands(str(config_file), new_commands)

    with open(config_file) as f:
        data = yaml.safe_load(f)

    # Commands updated
    assert len(data["commands"]["actions"]) == 1
    assert data["commands"]["actions"][0]["label"] == "NEW ACTION"
    assert len(data["commands"]["templates"]) == 1
    assert data["commands"]["templates"][0]["label"] == "NEW TPL"
    # Other fields preserved
    assert data["repos"]["test"]["path"] == "/tmp"
    assert data["max_concurrent_sessions"] == 8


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


def test_repo_config_with_model_and_prompt(tmp_path):
    """Repo config accepts optional model and append_system_prompt fields."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {
            "my-project": {
                "path": "/home/user/project",
                "model": "opus",
                "append_system_prompt": "This is a Python web app.",
            },
            "simple-repo": {
                "path": "/tmp/simple",
            },
        },
    }))

    config = load_config(str(config_file))
    assert config.repos["my-project"].model == "opus"
    assert config.repos["my-project"].append_system_prompt == "This is a Python web app."
    # Defaults to empty when not specified
    assert config.repos["simple-repo"].model == ""
    assert config.repos["simple-repo"].append_system_prompt == ""


def test_save_repos_updates_model_and_prompt(tmp_path):
    """save_repos() updates repo model/prompt in YAML and preserves other fields."""
    from warren.config import save_repos

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {
            "my-project": {
                "path": "/home/user/project",
                "git_url": "git@github.com:user/project.git",
                "model": "",
                "append_system_prompt": "",
            },
            "other": {
                "path": "/tmp/other",
            },
        },
        "max_concurrent_sessions": 4,
        "commands": {"actions": [{"label": "TEST", "prompt": "run tests"}], "templates": []},
    }))

    save_repos(str(config_file), {
        "my-project": {"model": "opus", "append_system_prompt": "This is a web app."},
        "other": {"model": "haiku", "append_system_prompt": ""},
    })

    with open(config_file) as f:
        data = yaml.safe_load(f)

    # Repo settings updated
    assert data["repos"]["my-project"]["model"] == "opus"
    assert data["repos"]["my-project"]["append_system_prompt"] == "This is a web app."
    assert data["repos"]["other"]["model"] == "haiku"
    # path, git_url preserved
    assert data["repos"]["my-project"]["path"] == "/home/user/project"
    assert data["repos"]["my-project"]["git_url"] == "git@github.com:user/project.git"
    assert data["repos"]["other"]["path"] == "/tmp/other"
    # Other config fields preserved
    assert data["max_concurrent_sessions"] == 4
    assert data["commands"]["actions"][0]["label"] == "TEST"


def test_settings_backend_defaults():
    """Settings defaults to 'nanoclaw' backend."""
    from warren.config import Settings

    s = Settings(anthropic_api_key="sk-test")
    assert s.backend == "nanoclaw"
    assert s.data_dir == "data"


def test_config_with_backend_config(tmp_path):
    """backend_config section parsed from YAML."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
        "backend_config": {
            "direct": {"claude_bin": "claude", "max_concurrent": 2},
            "nanoclaw": {"ipc_dir": "/opt/warren-data/ipc"},
        },
    }))

    config = load_config(str(config_file))
    assert config.backend_config["direct"]["claude_bin"] == "claude"
    assert config.backend_config["nanoclaw"]["ipc_dir"] == "/opt/warren-data/ipc"


def test_config_without_backend_config(tmp_path):
    """backend_config is optional -- defaults to empty dict."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
    }))

    config = load_config(str(config_file))
    assert config.backend_config == {}


def test_workflow_config_from_yaml():
    """Workflows parsed from dict with label, steps, and optional input."""
    from warren.config import WarrenConfig, WorkflowConfig  # noqa: F401

    data = {
        "workflows": {
            "deploy": {
                "label": "Deploy",
                "steps": [
                    "Pull latest from main",
                    "Run the test suite",
                    "Push to production",
                ],
            },
            "pr-review": {
                "label": "Review PR",
                "input": "pr_url",
                "steps": [
                    "Fetch the PR diff",
                    "Review for bugs and style",
                ],
            },
        }
    }
    config = WarrenConfig(**data)
    assert len(config.workflows) == 2
    assert config.workflows["deploy"].label == "Deploy"
    assert len(config.workflows["deploy"].steps) == 3
    assert config.workflows["deploy"].input is None
    assert config.workflows["pr-review"].input == "pr_url"


def test_workflow_config_defaults_empty():
    """Workflows default to empty dict when not specified."""
    from warren.config import WarrenConfig

    config = WarrenConfig()
    assert config.workflows == {}
