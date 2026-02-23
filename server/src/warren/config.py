"""Configuration from environment variables and YAML."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings


class RepoConfig(BaseModel):
    path: str
    git_url: str = ""
    model: str = ""
    append_system_prompt: str = ""


class ActionConfig(BaseModel):
    label: str
    prompt: str


class TemplateConfig(BaseModel):
    label: str
    prompt: str


class WorkflowConfig(BaseModel):
    label: str
    steps: list[str]
    input: str | None = None


class CommandsConfig(BaseModel):
    actions: list[ActionConfig] = []
    templates: list[TemplateConfig] = []


class WarrenConfig(BaseModel):
    """Loaded from config.yaml."""

    repos: dict[str, RepoConfig] = {}
    commands: CommandsConfig = CommandsConfig()
    max_concurrent_sessions: int = 4
    idle_timeout_minutes: int = 10
    suspend_timeout_hours: int = 2
    cleanup_days: int = 7
    workflows: dict[str, WorkflowConfig] = {}
    backend_config: dict[str, dict] = {}


class Settings(BaseSettings):
    """Loaded from environment variables."""

    model_config = {"env_prefix": "WARREN_"}

    host: str = "0.0.0.0"
    port: int = 4030
    claude_bin: str = "claude"
    db: str = "warren.db"
    config: str = "config.yaml"
    anthropic_api_key: str = ""
    admin_token: str = ""
    backend: str = "nanoclaw"
    data_dir: str = "data"
    nanoclaw_db: str = ""
    nanoclaw_ipc_dir: str = ""
    voice_enabled: bool = False
    voice_port: int = 443
    internal_secret: str = ""


def save_commands(path: str, commands: CommandsConfig) -> None:
    """Update the commands section in the YAML config file, preserving other fields."""
    p = Path(path)
    with open(p) as f:
        data = yaml.safe_load(f) or {}
    data["commands"] = commands.model_dump()
    with open(p, "w") as f:
        yaml.dump(data, f, default_flow_style=False)


def save_repos(path: str, repos: dict[str, dict[str, str]]) -> None:
    """Update model and append_system_prompt for repos in the YAML config file."""
    p = Path(path)
    with open(p) as f:
        data = yaml.safe_load(f) or {}
    existing = data.get("repos", {})
    for name, updates in repos.items():
        if name in existing:
            existing[name]["model"] = updates.get("model", "")
            existing[name]["append_system_prompt"] = updates.get("append_system_prompt", "")
    data["repos"] = existing
    with open(p, "w") as f:
        yaml.dump(data, f, default_flow_style=False)


def load_config(path: str) -> WarrenConfig:
    """Load repo configuration from YAML file."""
    p = Path(path)
    if not p.exists():
        return WarrenConfig()
    with open(p) as f:
        data = yaml.safe_load(f) or {}
    return WarrenConfig(**data)
