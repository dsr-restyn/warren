# CLAUDE.md

## What is this

Warren bridges Rabbit R1 to Claude Code sessions over HTTPS. A FastAPI server
manages Claude Code CLI subprocesses. An R1 Creation provides the 240x282 UI.

## Commands

cd server && uv sync --extra dev    # Setup
cd server && uv run ruff check src/ tests/   # Lint
cd server && uv run pytest tests/ -v         # Test
cd server && uv run python -m warren         # Run

## Architecture

server/src/warren/
  app.py            # FastAPI, endpoints, SSE
  adapters/         # Backend adapter interface + implementations
    __init__.py     # BackendAdapter protocol, BackendMessage, BackendEvent
    direct.py       # DirectAdapter (bare Claude CLI via subprocess)
    nanoclaw.py     # NanoClawAdapter stub (file-based IPC)
  claude_runner.py  # Claude CLI subprocess manager
  lifecycle.py      # Background session lifecycle sweep
  auth.py           # QR pairing, device tokens
  db.py             # SQLite (sessions, tokens)
  config.py         # pydantic-settings + YAML

creation/           # R1 WebView (vanilla HTML/CSS/JS)

## Extension Points

### Add a backend adapter
Create `server/src/warren/adapters/{name}.py` implementing the `BackendAdapter`
protocol from `warren.adapters`. Register it in `create_adapter()` in `app.py`.
Add backend-specific config under `backend_config` in config.yaml.

### Add an API endpoint
Add a route inside `create_app()` in `app.py`. Use `Depends(require_auth)` for
device-token auth or `Depends(require_admin)` for admin-only access.

### Add a skill
Create `.claude/skills/{name}/SKILL.md`. The skill is automatically available
to Claude Code when working in the Warren repo.

### Key abstractions
- `BackendAdapter` (`server/src/warren/adapters/__init__.py`) — protocol for AI backends
- `BackendMessage` / `BackendEvent` — message types for adapter communication
- `DirectAdapter` (`server/src/warren/adapters/direct.py`) — bare Claude CLI adapter
- `Database` (`server/src/warren/db.py`) — SQLite via aiosqlite
- `WarrenConfig` / `Settings` (`server/src/warren/config.py`) — YAML + env config
