# Warren

Talk to Claude Code from a Rabbit R1.

Warren bridges the R1's voice PTT and WebView interfaces to Claude Code sessions via NanoClaw. A FastAPI server handles auth, session management, and event routing. NanoClaw orchestrates agent containers. An R1 Creation provides the 240x282 terminal UI.

```
R1 PTT (Voice) ───────WebSocket───┐
                                   ├── Warren ──IPC──▶ NanoClaw ──▶ Agent containers
R1 Creation (240x282 WebView) ─SSE┘
```

## Prerequisites

- [Anthropic API key](https://console.anthropic.com/)
- Rabbit R1 (or any browser for testing)
- A server reachable over HTTPS (required for R1 WebView and voice)
- Docker (for NanoClaw agent containers)

## Setup

### Docker Compose (recommended)

```bash
git clone --recurse-submodules https://github.com/dsr-restyn/warren.git
cd warren
```

Set required environment variables:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_ADMIN_TOKEN=your-secret-admin-token
export WARREN_INTERNAL_SECRET=your-internal-secret
```

Start both services:

```bash
docker compose up -d
```

Put a reverse proxy (nginx, Caddy, Traefik) in front of port 4030 to terminate TLS.

### Bare metal

```bash
git clone --recurse-submodules https://github.com/dsr-restyn/warren.git
cd warren/server
uv sync
cp config.yaml.example config.yaml
# Edit config.yaml: add your repo paths
```

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_ADMIN_TOKEN=your-secret-admin-token
export WARREN_INTERNAL_SECRET=your-internal-secret
uv run python -m warren
# Listens on 0.0.0.0:4030
```

## Pairing your R1

1. Navigate to `https://your-server/admin` in a browser and enter your admin token.
2. Go to `/install/qr` to generate a pairing QR code.
3. Scan the QR code with your R1. The Warren Creation loads in the R1 WebView.

For voice PTT pairing: `GET /pair/voice/qr` generates a QR for the R1's native voice assistant.

## Usage

- **Voice (primary)** — press and hold the R1 PTT button, speak your request. Sessions are created automatically.
- **Creation UI** — monitor active sessions, view tool use output, access command palette.
- **Command palette** — tap [CMD] for quick actions and prompt templates defined in `config.yaml`.

Sessions auto-transition based on inactivity: `active → idle → suspended → terminated`. Thresholds are set in `config.yaml`.

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | (required) | Anthropic API key for Claude Code |
| `WARREN_ADMIN_TOKEN` | (required) | Token for admin operations (pairing, config) |
| `WARREN_INTERNAL_SECRET` | (required) | Shared secret for NanoClaw ↔ Warren auth |
| `WARREN_CONFIG` | `config.yaml` | Path to YAML config file |
| `WARREN_DB` | `warren.db` | Path to SQLite database |
| `WARREN_HOST` | `0.0.0.0` | Server bind address |
| `WARREN_PORT` | `4030` | Server port |
| `WARREN_NANOCLAW_IPC_DIR` | | Path to NanoClaw IPC directory |
| `WARREN_NANOCLAW_DB` | | Path to NanoClaw SQLite database |
| `WARREN_VOICE_ENABLED` | `false` | Enable voice WebSocket endpoint |
| `WARREN_VOICE_PORT` | `443` | Port advertised in voice pairing QR |

## Configuration

Copy `server/config.yaml.example` to `config.yaml` and edit it:

```yaml
# Repositories Warren can access.
# git_url is optional (used for auto-clone on container start).
repos:
  my-project:
    path: /home/user/projects/my-project
    git_url: git@github.com:user/my-project.git

# Command palette entries shown in the R1 UI.
commands:
  actions:
    - label: RUN TESTS
      prompt: run the test suite
    - label: LINT
      prompt: run the linter and fix any issues
  templates:
    - label: FIX BUG
      prompt: "fix the bug in {description}"
    - label: ADD FEATURE
      prompt: "implement {description}"

# Session limits and lifecycle timeouts
max_concurrent_sessions: 4
idle_timeout_minutes: 10
suspend_timeout_hours: 2
cleanup_days: 7
```

## Development

```bash
cd server
uv sync --extra dev

uv run ruff check src/ tests/   # Lint
uv run pytest tests/ -v         # Unit tests
```

### E2E Tests

Run against a local docker-compose stack with a mock Claude CLI (no API key needed):

```bash
docker compose -f tests/e2e/docker-compose.test.yml up -d --build
WARREN_E2E_URL=http://localhost:14030 uv run --directory server pytest tests/e2e/ -v
docker compose -f tests/e2e/docker-compose.test.yml down -v
```

## Architecture

| File | Purpose |
|---|---|
| `server/src/warren/app.py` | FastAPI app, endpoints, SSE streaming |
| `server/src/warren/adapters/nanoclaw.py` | NanoClaw IPC adapter |
| `server/src/warren/voice.py` | Voice WebSocket handler (OpenClaw protocol) |
| `server/src/warren/bus.py` | SessionBus pub/sub (multi-consumer events) |
| `server/src/warren/lifecycle.py` | Background session lifecycle sweep |
| `server/src/warren/auth.py` | QR pairing, device tokens |
| `server/src/warren/db.py` | SQLite (sessions, tokens, messages) |
| `server/src/warren/config.py` | pydantic-settings + YAML config |
| `creation/` | R1 WebView (vanilla HTML/CSS/JS) |
| `nanoclaw/` | Agent container orchestrator (git submodule) |

## License

MIT
