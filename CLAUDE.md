# CLAUDE.md

## What is this

Warren bridges Rabbit R1 to arbitrary personal AI agents over HTTPS. A FastAPI
server proxies sessions to an agent over a WebSocket protocol (see
`PROTOCOL.md`), or to local Orca terminals. An R1 Creation provides the 240x282 UI.

## Commands

cd server && uv sync --extra dev    # Setup
cd server && uv run ruff check src/ tests/   # Lint
cd server && uv run pytest tests/ -v         # Unit tests
cd server && uv run python -m warren         # Run

# E2E tests (requires Docker):
docker compose -f tests/e2e/docker-compose.test.yml up -d --build
WARREN_E2E_URL=http://localhost:14030 uv run --directory server pytest tests/e2e/ -v
docker compose -f tests/e2e/docker-compose.test.yml down -v

## Architecture

server/src/warren/
  app.py            # FastAPI, endpoints, SSE, WebSocket
  adapters/         # Backend adapter interface + implementations
    __init__.py     # BackendAdapter protocol, BackendMessage, BackendEvent
    websocket.py    # AgentWebSocketAdapter (WebSocket proxy, default)
    orca.py         # OrcaAdapter (local Orca terminal control)
  bus.py            # SessionBus pub/sub (multi-consumer event delivery)
  voice.py          # Voice WebSocket handler (OpenClaw protocol)
  voice_protocol.py # OpenClaw message builders/parsers
  lifecycle.py      # Background session lifecycle sweep
  auth.py           # QR pairing, device tokens, voice QR
  db.py             # SQLite (sessions, tokens)
  config.py         # pydantic-settings + YAML

creation/           # R1 WebView (vanilla HTML/CSS/JS)
  index.html        # Views: sessions, chat, new, monitor, palette
  js/api.js         # Warren API client (fetch + SSE)
  js/app.js         # View router, rendering, hardware bindings
  css/styles.css    # CRT terminal theme

## Extension Points

### Add an API endpoint
Add a route inside `create_app()` in `app.py`. Use `Depends(require_auth)` for
device-token auth or `Depends(require_admin)` for admin-only access.

### Add a skill
Create `.claude/skills/{name}/SKILL.md`. The skill is automatically available
to Claude Code when working in the Warren repo.

### Key abstractions
- `BackendAdapter` (`server/src/warren/adapters/__init__.py`) — protocol for AI backends
- `BackendMessage` / `BackendEvent` — message types for adapter communication
- `AgentWebSocketAdapter` (`server/src/warren/adapters/websocket.py`) — WebSocket agent proxy
- `OrcaAdapter` (`server/src/warren/adapters/orca.py`) — local Orca terminal control
- `SessionBus` (`server/src/warren/bus.py`) — pub/sub for multi-consumer event delivery
- `Database` (`server/src/warren/db.py`) — SQLite via aiosqlite
- `WarrenConfig` / `Settings` (`server/src/warren/config.py`) — YAML + env config

### Choose a backend
Set `WARREN_BACKEND` (or `backend` in config). Options:
- `websocket` (default) — agents connect as clients to `ws[s]://<host>/api/agent/ws`.
  Set `WARREN_INTERNAL_SECRET` to require token auth on that endpoint. See `PROTOCOL.md`
  and `examples/agent.py` for the client protocol.
- `orca` — control local Orca-managed terminals from the R1 (requires the `orca` CLI).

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
                                   ├── Warren ──adapter──▶ Agent (WebSocket) / Orca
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

### Agent WebSocket Protocol (Agent ↔ Warren)

The default `websocket` backend exposes `ws[s]://<host>/api/agent/ws`. Agents
connect as clients, receive `BackendMessage` frames (`new_session`,
`user_message`, `cancel`) and stream back `BackendEvent` frames (`text`, `tool`,
`result`, `status`, `error`). Full schema and a reference client live in
`PROTOCOL.md` and `examples/agent.py`.

## Coding Guidelines

- Fix root causes, not symptoms. Investigate before patching.
- Run lint and tests before declaring work done (see Commands above).
- Never leave debug code (console.log, banners, print statements) in production.
- Keep changes minimal — only modify what's needed for the task.
