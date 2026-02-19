# Warren: Talk to Claude Code from Rabbit R1

**Goal:** Bridge the Rabbit R1 to Claude Code sessions over HTTPS, enabling voice-driven development from a pocket device.

**Approach:** Thin HTTP relay. A FastAPI server manages Claude Code CLI subprocesses. An R1 Creation (WebView) provides the UI. SSE streams responses back in real time.

## Architecture

```
R1 Creation (240x282 WebView)
         │
         │  HTTPS (fetch + SSE)
         ▼
Warren Server (FastAPI on dedicated VPS)
├── POST /sessions        — create session
├── POST /sessions/{id}/msg — send message
├── GET  /sessions/{id}/stream — SSE output
├── GET  /sessions        — list sessions
├── DELETE /sessions/{id} — terminate
├── GET  /pair            — QR code for pairing
├── POST /pair/confirm    — exchange token
│
│  Process Pool
│  ├── claude --resume abc123 --print (agora/)
│  ├── claude --print (polis/)
│  └── (spawned on demand, max 4)
│
│  SQLite (sessions table)
│  config.yaml (repo paths)
```

## Project Structure

```
warren/                          # dsr-restyn/warren (public, MIT)
├── server/                      # Session manager (Python/FastAPI)
│   ├── src/warren/
│   │   ├── app.py               # FastAPI app, SSE, auth middleware
│   │   ├── sessions.py          # Claude CLI process manager
│   │   ├── auth.py              # QR pairing, token management
│   │   └── config.py            # pydantic-settings + YAML repo config
│   ├── pyproject.toml
│   └── Dockerfile
├── creation/                    # R1 Creation (static HTML/CSS/JS)
│   ├── index.html               # 240x282 UI
│   ├── css/styles.css
│   ├── js/app.js                # Session switching, message display
│   ├── js/api.js                # fetch() calls, SSE client
│   └── js/hardware.js           # PTT, scroll wheel bindings
├── docs/
├── LICENSE                      # MIT
└── README.md
```

## Session Manager Server

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/pair` | Returns QR code PNG (server URL + one-time pairing token) |
| `POST` | `/pair/confirm` | R1 sends pairing token, receives persistent device token |
| `POST` | `/sessions` | Create new session (repo, initial message) |
| `GET` | `/sessions` | List active + resumable sessions |
| `POST` | `/sessions/{id}/msg` | Send message to active session |
| `GET` | `/sessions/{id}/stream` | SSE stream of session output |
| `DELETE` | `/sessions/{id}` | Terminate session |
| `GET` | `/repos` | List configured repos |
| `GET` | `/health` | Health check |

### Process Management

Each session is a `claude` CLI subprocess:
- New: `claude --print -p "<message>"` in the repo directory
- Resumed: `claude --resume <id> --print` in the repo directory
- Stdin pipe for sending subsequent messages
- Stdout parsed into structured SSE events
- Max 4 concurrent active sessions

### Session Lifecycle

```
new → active → idle (10 min) → suspended (2 hours, process killed)
                                    │
                                    ▼ resume → active
suspended (7 days) → terminated
```

SQLite schema:

```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    repo TEXT NOT NULL,
    status TEXT DEFAULT 'active',
    created_at TEXT NOT NULL,
    last_active TEXT NOT NULL
);
```

Background task every 60 seconds manages state transitions. Suspended sessions are resumable via Claude Code's `--resume` flag.

### Auth

- Server generates pairing token (32-byte hex) encoded in QR code with server URL
- R1 scans QR, sends token to `/pair/confirm`, receives persistent device token
- Device token stored in R1's `creationStorage.secure` (hardware-encrypted)
- All requests require `Authorization: Bearer <device_token>`
- Pairing tokens expire after 5 minutes

## R1 Creation

240x282px single-page web app with three views:

**Sessions view (home):** List of sessions with status indicators. Scroll wheel navigates. Side click opens selected session. "New Session" button at bottom.

**Chat view:** Session name at top, scrollable response area, PTT indicator. Long press = voice input (R1 STT), short click = send typed message. Scroll wheel scrolls history.

**New Session view:** Repo selector (populated from server), optional initial message, start button.

### Hardware Mappings

| R1 Input | Action |
|---|---|
| Side click (short) | Open session / send message |
| Long press + release | PTT → R1 STT → send transcription |
| Scroll up/down | Navigate list / scroll chat |

## SSE Protocol

Event types streamed from server to R1:

| Event | Payload | R1 renders as |
|---|---|---|
| `status` | `{state: "working\|waiting\|done\|error"}` | Spinner / ready indicator |
| `tool` | `{action, file?, cmd?}` | "Editing app.py" / "Running tests" |
| `text` | `{content}` | Claude's response text |
| `result` | `{type, url?, summary?}` | PR link, test results (highlighted) |
| `error` | `{message}` | Error display |

Server parses Claude Code's stdout into these event types. SSE reconnection supported via `Last-Event-ID` and server-side ring buffer for replay.

## Repo Configuration

Static YAML config on the server:

```yaml
repos:
  agora:
    path: /home/deploy/repos/agora
  ergon:
    path: /home/deploy/repos/ergon
  polis:
    path: /home/deploy/repos/polis
  x402-tools:
    path: /home/deploy/repos/x402-tools
  warren:
    path: /home/deploy/repos/warren

max_concurrent_sessions: 4
idle_timeout_minutes: 10
suspend_timeout_hours: 2
cleanup_days: 7
```

### Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `WARREN_CONFIG` | `config.yaml` | Path to config file |
| `WARREN_DB` | `warren.db` | SQLite path |
| `WARREN_HOST` | `0.0.0.0` | Listen host |
| `WARREN_PORT` | `4030` | Listen port |
| `WARREN_CLAUDE_BIN` | `claude` | Claude CLI binary path |
| `ANTHROPIC_API_KEY` | _(required)_ | For Claude Code |

## Deployment

- **VPS:** New dedicated droplet (2 vCPU, 4GB RAM)
- **Domain:** `warren.agorax402.io` (Cloudflare proxied, separate VPS from agora)
- **Managed by:** Dokploy with host volume mounts
- **Container mounts:** repos, SSH keys, git config, claude config, warren data
- **TLS:** Traefik via Dokploy
- **CI:** GitHub Actions (lint + test), Dokploy webhook auto-deploy on push to main

Docker Compose (managed by Dokploy):

```yaml
services:
  warren:
    build: ./server
    ports:
      - "4030:4030"
    volumes:
      - /home/deploy/repos:/home/deploy/repos
      - /home/deploy/.ssh:/home/appuser/.ssh:ro
      - /home/deploy/.gitconfig:/home/appuser/.gitconfig:ro
      - /home/deploy/.claude:/home/appuser/.claude
      - /home/deploy/warren-data:/data
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - WARREN_CONFIG=/data/config.yaml
      - WARREN_DB=/data/warren.db
    restart: unless-stopped
```

Dockerfile uses Claude Code standalone binary (no Node.js dependency).

## Open Source

- Public repo: `dsr-restyn/warren`, MIT license
- `config.yaml.example` with placeholder paths
- `.gitignore`: config.yaml, warren.db, .env
- README: what it does, setup guide, architecture diagram, config reference
