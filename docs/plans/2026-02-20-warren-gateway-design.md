# Warren Universal AI Gateway Design

## Summary

Warren becomes a universal AI gateway. Instead of building container
orchestration, scheduling, and swarm infrastructure natively, Warren
uses a backend adapter interface. The R1 talks to Warren. Warren talks
to whatever backend handles AI execution.

NanoClaw becomes the first managed backend via file-based IPC. Warren's
current bare Claude CLI mode becomes the "direct" backend adapter.
AI-native patterns (skills, self-setup, self-healing) are built in
Warren's `.claude/skills/` to be extracted to a reusable library later.

**Supersedes:** `2026-02-20-nanoclaw-integration-design.md` (native build
approach). That design assumed Warren would port NanoClaw's internals to
Python. This design keeps NanoClaw intact and makes Warren a thin adapter.

---

## Architecture

```
R1 Device
  |
  | HTTPS / SSE
  v
+----------------------------------------------+
|  Warren (FastAPI)                            |
|                                              |
|  R1 Interface:        Backend Adapters:      |
|  - QR pairing         - DirectAdapter        |
|  - Session routing       (bare claude CLI)   |
|  - SSE streaming       - NanoClawAdapter     |
|  - Command palette       (file-based IPC)    |
|  - Creation serving    - [Future adapters]   |
|                                              |
|  AI-Native:                                  |
|  - .claude/skills/*                          |
|  - Self-setup (/setup)                       |
|  - Self-healing (/debug)                     |
|  - Self-extending (/customize)               |
+----------------------------------------------+
       |                        |
       | subprocess             | file IPC
       v                        v
  claude CLI             NanoClaw (Node.js)
  (local dev)               |
                             | docker run
                             v
                        +----------+  +----------+
                        | Agent A  |  | Agent B  |
                        +----------+  +----------+
```

**Warren owns:**
- R1 UI, device management, auth, pairing
- Session routing and protocol translation
- Backend adapter interface and adapter implementations
- AI-native skills for self-setup, customization, debugging
- Config (which backend, backend-specific settings)

**Warren does NOT own:**
- Container orchestration (NanoClaw)
- Cron scheduling (NanoClaw)
- Swarm orchestration (NanoClaw)
- Notifications (NanoClaw)
- AI execution (backend)

---

## Part 1: Backend Adapter Interface

Message-based, not RPC. Warren sends messages into the adapter and
receives events back. The adapter is a bidirectional event pipe.

### Protocol

```python
class BackendAdapter(Protocol):
    async def send(self, message: BackendMessage) -> None:
        """Send a message to the backend."""
        ...

    def events(self) -> AsyncIterator[BackendEvent]:
        """Stream of events from the backend."""
        ...

    async def start(self) -> None:
        """Initialize the adapter."""
        ...

    async def stop(self) -> None:
        """Graceful shutdown."""
        ...
```

### Message and Event Types

```python
@dataclass
class BackendMessage:
    kind: str
    session_id: str | None = None
    payload: dict = field(default_factory=dict)

@dataclass
class BackendEvent:
    kind: str
    session_id: str
    data: dict = field(default_factory=dict)
```

Message kinds: `new_session`, `user_message`, `cancel`

Event kinds: `text`, `tool_use`, `result`, `status`, `error`

Adapters translate between Warren's vocabulary and whatever the backend
speaks. Warren's app.py never knows which backend it's talking to.

---

## Part 2: DirectAdapter

Refactors the current `ClaudeRunner` into the adapter interface. This is
what Warren does today, wrapped in the new abstraction.

- `new_session` message -> spawn `claude` subprocess with `--print`,
  `--output-format stream-json`
- Subprocess stdout -> parsed into `BackendEvent`s via existing
  `parse_stream_line()`
- `user_message` message -> spawn subprocess with `--resume`
- `cancel` message -> terminate subprocess

No behavioral change from the user's perspective. Existing R1 sessions
work exactly as before. This adapter is the default for local
development and simple deployments.

---

## Part 3: NanoClawAdapter

Communicates with NanoClaw via its file-based IPC protocol. Both
services run on the same VPS.

### IPC Flow

1. Warren writes a task request file to the shared IPC directory
2. NanoClaw's IPC watcher picks it up and spawns a container
3. Container runs Claude CLI, writes output with sentinel markers
4. NanoClaw writes result files to IPC directory
5. Warren's adapter polls/watches for result files
6. Adapter translates results to `BackendEvent`s for SSE streaming

### Session Mapping

The adapter maintains a mapping between Warren session IDs and
NanoClaw task/container IDs. Stored in Warren's SQLite for
persistence across restarts.

### NanoClaw IPC Protocol

Exact file format and polling mechanics TBD during implementation --
requires detailed reading of NanoClaw's `src/ipc.ts`. The high-level
pattern is file-based message passing with structured JSON payloads.

---

## Part 4: AI-Native Skills

Built directly in Warren's `.claude/skills/`. Follows NanoClaw's
philosophy: "Fix it. Don't tell the user to go fix it themselves."

### Skills

```
.claude/skills/
  setup/
    SKILL.md             # VPS deployment wizard
    scripts/
      01-check-env.sh    # Detect OS, Python, Docker, Node
      02-install-deps.sh # uv sync, NanoClaw setup
      03-configure.sh    # config.yaml, .env, Dokploy volumes
      04-verify.sh       # End-to-end health check
  customize/
    SKILL.md             # Open-ended: "add X to Warren"
  debug/
    SKILL.md             # Diagnose adapter, IPC, containers
```

### Structured Status Blocks

Health check scripts emit JSON:
```json
{"component": "warren", "status": "ok", "version": "0.2.0"}
{"component": "nanoclaw", "status": "ok", "version": "1.0.0"}
{"component": "ipc", "status": "error", "detail": "shared volume not mounted"}
{"component": "docker", "status": "ok", "version": "24.0.7"}
```

The `/debug` skill reads these and fixes problems automatically.

### Self-Documenting CLAUDE.md

Warren's CLAUDE.md expands with extension points:

```
## Extension Points

To add a backend adapter: create server/src/warren/adapters/{name}.py
implementing BackendAdapter protocol. Register in config.py.

To add an API endpoint: add route in app.py inside create_app().

To add a skill: create .claude/skills/{name}/SKILL.md.
```

### Future: Extractable Patterns

These patterns (structured status blocks, skill anatomy, self-healing
loops, fix-it philosophy) are designed to be extracted into a standalone
patterns library later. Warren is the proving ground.

---

## Part 5: Deployment

Two Dokploy services on the same VPS:

### Warren Service
- FastAPI container (current setup, mostly unchanged)
- Shared volume: `/opt/warren-data/ipc/` for NanoClaw IPC
- Environment: `WARREN_BACKEND=nanoclaw` (or `direct` for standalone)

### NanoClaw Service
- Node.js container
- Docker socket mounted: `/var/run/docker.sock`
- Shared volume: `/opt/warren-data/ipc/` for Warren IPC
- NanoClaw's own config for repos, container profiles, scheduled tasks

### Setup Flow (guided by /setup skill)

1. Deploy Warren via Dokploy (existing workflow)
2. Deploy NanoClaw via Dokploy (new service)
3. Configure shared volume in both services
4. Mount Docker socket in NanoClaw service
5. Set `WARREN_BACKEND=nanoclaw` in Warren
6. Configure NanoClaw repos, tasks, and container profiles
7. Verify end-to-end: R1 -> Warren -> NanoClaw -> container -> response

---

## Part 6: Config Changes

### Settings (env vars)

```python
class Settings(BaseSettings):
    # ... existing ...
    backend: str = "direct"       # "direct" or "nanoclaw"
    data_dir: str = "data"        # shared data directory
```

### Config (YAML)

```yaml
backend_config:
  direct:
    claude_bin: claude
    max_concurrent: 4
  nanoclaw:
    ipc_dir: /opt/warren-data/ipc
```

---

## Part 7: API Surface

R1-facing API is mostly unchanged. The backend adapter is invisible
to clients.

Existing endpoints work identically:
- `POST /sessions` -> creates session via whichever backend
- `POST /sessions/{id}/msg` -> sends message via adapter
- `GET /sessions/{id}/stream` -> SSE from adapter events
- All auth, pairing, config endpoints unchanged

Optional future additions (proxy to NanoClaw):
- `GET /api/tasks` -> scheduled task status
- `GET /api/monitor/health` -> system health
- These would be thin proxies reading NanoClaw's state

---

## New/Modified Files

```
server/src/warren/
  adapters/
    __init__.py          # BackendAdapter protocol, message/event types
    direct.py            # DirectAdapter (refactored ClaudeRunner)
    nanoclaw.py          # NanoClawAdapter (file-based IPC)
  config.py              # + backend, data_dir settings

.claude/skills/
  setup/SKILL.md + scripts/
  customize/SKILL.md
  debug/SKILL.md

CLAUDE.md                # + extension points
```

## Dependencies

- No new Python dependencies for the adapter interface
- NanoClaw installed separately (Node.js)
- Docker on VPS (for NanoClaw's container runtime)
