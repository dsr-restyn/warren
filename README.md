# Warren

Talk to Claude Code from a Rabbit R1.

Warren bridges the R1's WebView to Claude Code CLI sessions over HTTPS. A FastAPI server manages Claude Code subprocesses on a VPS. An R1 Creation provides the 240x282 terminal UI.

```
R1 Creation (240x282 WebView)
         │
         │  HTTPS (fetch + SSE)
         ▼
Warren Server (FastAPI)
├── Claude Code subprocess pool (max 4 concurrent)
├── SQLite (sessions, device tokens, messages)
└── config.yaml (repo paths, commands, timeouts)
```

## Prerequisites

- [Anthropic API key](https://console.anthropic.com/)
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed on the server
- Rabbit R1 (or any browser for testing)
- A server reachable over HTTPS (required for the R1 WebView)

## Setup

### Option A: Docker (recommended)

```bash
git clone https://github.com/dsr-restyn/warren.git
cd warren
cp server/config.yaml.example server/config.yaml
# Edit config.yaml: add your repo paths and adjust timeouts
```

Edit `docker-compose.yml` to match your host paths. The default compose file mounts:

- `/home/deploy/repos` — your code repositories
- `/home/deploy/.ssh` — SSH keys for git access (read-only)
- `/home/deploy/.gitconfig` — git config (read-only)
- `/home/deploy/.claude` — Claude Code auth/config
- `/home/deploy/warren-data` — persistent database and config

Set required environment variables:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_ADMIN_TOKEN=your-secret-admin-token
```

Start the server:

```bash
docker compose up -d
```

Put a reverse proxy (nginx, Caddy, etc.) in front of port 4030 to terminate TLS.

### Option B: Bare metal

```bash
git clone https://github.com/dsr-restyn/warren.git
cd warren/server
uv sync
cp config.yaml.example config.yaml
# Edit config.yaml: add your repo paths and adjust timeouts
```

Set environment variables:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_ADMIN_TOKEN=your-secret-admin-token
export WARREN_CONFIG=/path/to/config.yaml
```

Run the server:

```bash
uv run python -m warren
# Listens on 0.0.0.0:4030
```

The R1 WebView requires HTTPS. Use a reverse proxy to terminate TLS in front of Warren.

## Pairing your R1

1. Navigate to `https://your-server/admin` in a browser and enter your admin token.
2. Go to `/install/qr` to generate a pairing QR code.
3. Scan the QR code with your R1. The Warren Creation loads in the R1 WebView with your device token embedded.

The QR page is also accessible directly at `https://your-server/install/qr` once authenticated.

## Usage

From the R1 (or any browser pointed at your server):

- **New session** — pick a repo, name the session, and optionally send an opening prompt
- **Chat** — messages stream back in real time via SSE
- **Command palette** — tap the [CMD] button to access quick actions and prompt templates defined in `config.yaml`
- **Swipe to delete** — swipe left on a session to remove it

Sessions auto-transition based on inactivity: `active → idle → suspended → terminated`. Thresholds are set in `config.yaml`.

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | (required) | Anthropic API key for Claude Code |
| `WARREN_ADMIN_TOKEN` | (required) | Token for admin operations (pairing, config) |
| `WARREN_CONFIG` | `config.yaml` | Path to YAML config file |
| `WARREN_DB` | `warren.db` | Path to SQLite database |
| `WARREN_HOST` | `0.0.0.0` | Server bind address |
| `WARREN_PORT` | `4030` | Server port |
| `WARREN_CLAUDE_BIN` | `claude` | Path to Claude Code CLI binary |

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
# Actions send their prompt immediately. Templates prompt for user input first.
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
uv run pytest tests/ -v         # Test
```

Set `WARREN_DEV=1` to enable hot reload during development:

```bash
WARREN_DEV=1 uv run python -m warren
```

## Architecture

| File | Purpose |
|---|---|
| `server/src/warren/app.py` | FastAPI app, endpoints, SSE streaming |
| `server/src/warren/claude_runner.py` | Claude CLI subprocess manager |
| `server/src/warren/lifecycle.py` | Background session lifecycle sweep |
| `server/src/warren/auth.py` | QR pairing, device tokens |
| `server/src/warren/db.py` | SQLite (sessions, tokens, messages) |
| `server/src/warren/config.py` | pydantic-settings + YAML config |
| `creation/` | R1 WebView (vanilla HTML/CSS/JS) |

## Experimental

**Speech-to-text:** Long-press the R1 side button to start recording. Enable with the `?stt=1` query parameter on the Creation URL. Audio is captured via MediaRecorder but transcription is not yet implemented — this is a work in progress.

## License

MIT
