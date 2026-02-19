# Warren

Talk to Claude Code from a Rabbit R1.

Warren bridges the R1's WebView to Claude Code CLI sessions over HTTPS. A FastAPI server manages Claude Code subprocesses on a VPS. An R1 Creation provides the 240×282 terminal UI.

```
R1 Creation (240x282 WebView)
         │
         │  HTTPS (fetch + SSE)
         ▼
Warren Server (FastAPI)
├── Claude Code subprocess pool (max 4 concurrent)
├── SQLite (sessions, device tokens)
└── config.yaml (repo paths)
```

## Requirements

- Python 3.11+
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed
- Anthropic API key

## Setup

### Server

```bash
cd server
uv sync --extra dev
cp config.yaml.example config.yaml
# Edit config.yaml: add repo paths, set timeouts
```

Set environment variables:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_CONFIG=/path/to/config.yaml
export WARREN_ADMIN_TOKEN=your-admin-token
```

Run:

```bash
uv run python -m warren
# Listens on :4030
```

### Docker

```bash
cp server/config.yaml.example server/config.yaml
# Edit config.yaml

docker compose up
```

The compose file mounts your repos, SSH keys, and git config into the container.

### R1 Creation

1. Start the server and navigate to `/pair` to get a QR code
2. Scan the QR code with your R1 to pair the device
3. A second QR code provides the Creation install URL with your device token embedded

## Usage

From the R1 (or any browser at `http://your-server:4030`):

- **New session** — pick a repo, name the session, optionally send an opening prompt
- **Chat** — messages stream back in real time via SSE
- **PTT** — hold the side button to dictate; release to send
- **Swipe to delete** — swipe left on a session to remove it

Sessions transition automatically: `active → idle → suspended → terminated` based on inactivity thresholds set in `config.yaml`.

## Configuration

`server/config.yaml`:

```yaml
repos:
  my-project:
    path: /home/user/projects/my-project
    git_url: git@github.com:user/my-project.git

max_concurrent_sessions: 4
idle_timeout_minutes: 10
suspend_timeout_hours: 2
cleanup_days: 7
```

## Development

```bash
cd server
uv run ruff check src/ tests/   # Lint
uv run pytest tests/ -v         # Test
```

## Architecture

| File | Purpose |
|------|---------|
| `server/src/warren/app.py` | FastAPI app, endpoints, SSE streaming |
| `server/src/warren/claude_runner.py` | Claude CLI subprocess manager |
| `server/src/warren/lifecycle.py` | Background session lifecycle sweep |
| `server/src/warren/auth.py` | QR pairing, device tokens |
| `server/src/warren/db.py` | SQLite (sessions, tokens) |
| `server/src/warren/config.py` | pydantic-settings + YAML config |
| `creation/` | R1 WebView (vanilla HTML/CSS/JS) |

## License

MIT
