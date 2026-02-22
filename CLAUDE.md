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
  app.py            # FastAPI, endpoints, SSE, WebSocket
  adapters/         # Backend adapter interface + implementations
    __init__.py     # BackendAdapter protocol, BackendMessage, BackendEvent
    direct.py       # DirectAdapter (bare Claude CLI via subprocess)
    nanoclaw.py     # NanoClawAdapter (file-based IPC + HTTP callback)
  bus.py            # SessionBus pub/sub (multi-consumer event delivery)
  voice.py          # Voice WebSocket handler (OpenClaw protocol)
  voice_protocol.py # OpenClaw message builders/parsers
  claude_runner.py  # Claude CLI subprocess manager
  lifecycle.py      # Background session lifecycle sweep
  auth.py           # QR pairing, device tokens, voice QR
  ipc.py            # NanoClaw IPC file writer (atomic JSON)
  nanoclaw_db.py    # Read-only NanoClaw SQLite for monitoring
  db.py             # SQLite (sessions, tokens)
  config.py         # pydantic-settings + YAML

creation/           # R1 WebView (vanilla HTML/CSS/JS)
  index.html        # Views: sessions, chat, new, monitor, palette
  js/api.js         # Warren API client (fetch + SSE)
  js/app.js         # View router, rendering, hardware bindings
  css/styles.css    # CRT terminal theme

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
- `SessionBus` (`server/src/warren/bus.py`) — pub/sub for multi-consumer event delivery
- `Database` (`server/src/warren/db.py`) — SQLite via aiosqlite
- `WarrenConfig` / `Settings` (`server/src/warren/config.py`) — YAML + env config
- `NanoClawAdapter` (`server/src/warren/adapters/nanoclaw.py`) — NanoClaw IPC adapter
- `NanoClawDbReader` (`server/src/warren/nanoclaw_db.py`) — read-only monitoring

### Deploy with NanoClaw
Set `WARREN_BACKEND=nanoclaw` and configure `backend_config` in config.yaml:
```yaml
backend_config:
  nanoclaw:
    ipc_dir: /opt/warren-data/ipc
    db_path: /opt/warren-data/nanoclaw.db
```
Both services need the shared volume `/opt/warren-data/` mounted.
NanoClaw needs `WARREN_CALLBACK_URL=http://warren:8000/internal/nanoclaw/callback`.

## R1 Creation Constraints

The frontend runs on a Rabbit R1 device:
- **240x282px viewport** — every pixel matters, test at this exact size
- **No devtools/console** — debug via server logs only
- **Touch-only** — tap, swipe, scroll wheel (no keyboard except text input)
- **Vanilla HTML/CSS/JS** — no frameworks, no build step, no npm
- **CRT terminal theme** — green-on-black, monospace, scanlines

## Voice Channel

Optional WebSocket voice endpoint for R1 PTT interaction. Enable with
`WARREN_VOICE_ENABLED=true`. Speaks the OpenClaw protocol at `/ws/voice`.
Voice messages route to the same sessions as the Creation UI via `SessionBus`.

Pair via `GET /pair/voice/qr` (admin). The QR encodes gateway connection info
for the R1's native voice assistant pairing.

## Event Flow

```
R1 Browser (Creation) ──HTTP/SSE──┐
                                   ├── Warren ──adapter──▶ NanoClaw
R1 PTT (Voice) ───────WebSocket───┘
```

### SSE Event Types (server → browser)

| type     | fields                    | trigger                        |
|----------|---------------------------|--------------------------------|
| `text`   | `content`                 | Agent text response            |
| `tool`   | `tool`, `summary`         | Agent tool use (Read, Bash...) |
| `result` | `summary`, `session_id`   | Agent finished (fires notify)  |
| `status` | `state` (working/waiting) | Typing indicator               |
| `error`  | `message`                 | Error occurred                 |

### NanoClaw Callback Types (NanoClaw → Warren)

POST `/internal/nanoclaw/callback`:
- `{type: "text", session_id, text}` — agent text
- `{type: "tool", session_id, tool, summary}` — tool progress
- `{type: "result", session_id, text, nanoclaw_session_id}` — completion

POST `/internal/nanoclaw/typing`:
- `{session_id, is_typing: bool}` — typing state

## Coding Guidelines

- Fix root causes, not symptoms. Investigate before patching.
- Run lint and tests before declaring work done (see Commands above).
- Never leave debug code (console.log, banners, print statements) in production.
- Keep changes minimal — only modify what's needed for the task.
