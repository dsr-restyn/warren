# Warren Autonomous Operations & AI-Native Platform Design

## Summary

Transform Warren from an AI-assisted tool into an AI-native platform. Three
capabilities layered together:

1. **Containerized execution** -- all Claude runs in Docker containers
2. **Autonomous operations** -- scheduled tasks, agent swarms, monitoring, ntfy.sh
3. **AI-native extensibility** -- skills, self-setup, self-healing, self-documentation

Inspired by studying NanoClaw's source code (github.com/qwibitai/nanoclaw).
Built entirely in Python within Warren's existing codebase.

## Architecture

```
+----------------------------------------------------------+
|  VPS                                                     |
|                                                          |
|  +----------------------------------------------------+  |
|  |  Warren (FastAPI)                                  |  |
|  |                                                    |  |
|  |  Interactive:           Autonomous:                |  |
|  |  - R1 sessions          - Task scheduler (cron)    |  |
|  |  - SSE streaming        - Swarm orchestrator       |  |
|  |  - QR pairing           - Health monitor           |  |
|  |  - Command palette      - ntfy.sh notifications    |  |
|  |                                                    |  |
|  |  Container runner:      AI-native:                 |  |
|  |  - Docker subprocess    - .claude/skills/*         |  |
|  |  - Mount security       - Self-setup (/setup)      |  |
|  |  - Session isolation    - Self-healing (/debug)    |  |
|  |                         - Self-extending           |  |
|  |                                                    |  |
|  |  /api/tasks/*  /api/swarms/*  /api/monitor/*       |  |
|  +----------------------------------------------------+  |
|       |                                                  |
|       | docker run ...                                   |
|       v                                                  |
|  +----------------------+  +----------------------+      |
|  |  Container A         |  |  Container B         |      |
|  |  claude -p "..."     |  |  claude -p "..."     |      |
|  +----------------------+  +----------------------+      |
|                                                          |
|  Cloudflare Tunnel                                       |
+----------------------------------------------------------+
```

---

## Part 1: AI-Native Extensibility

This comes first because it makes everything else easier to build and maintain.

### Warren Skills

Skills live in `.claude/skills/` in the Warren repo. They guide Claude Code
through complex operations on Warren itself.

```
.claude/skills/
  setup/
    SKILL.md             # VPS deployment wizard
    scripts/
      01-check-env.sh    # Detect OS, Docker, Python, node
      02-install-deps.sh # uv sync, npm install
      03-setup-docker.sh # Build container image
      04-configure.sh    # config.yaml, .env, systemd
      05-verify.sh       # End-to-end health check
  customize/
    SKILL.md             # Open-ended: "add X to Warren"
  debug/
    SKILL.md             # Diagnose containers, scheduler, networking
  add-notification/
    SKILL.md             # Add a notification channel
    add/                 # Template: notify_{channel}.py
    modify/              # Intent files for wiring
  add-scheduled-task/
    SKILL.md             # Define + test a new scheduled task
```

**Design principle from NanoClaw:** "When something is broken or missing, fix
it. Don't tell the user to go fix it themselves unless it genuinely requires
their manual action."

### Self-Documenting CLAUDE.md

Warren's CLAUDE.md expands to serve as an AI navigation guide:

```markdown
## Extension Points

To add a notification channel: create server/src/warren/notify_{name}.py
implementing send(title, message). Register in config.py NotifyChannel enum.

To add a scheduled task: add entry to config.yaml scheduled_tasks section.
See docs/plans/2026-02-20-nanoclaw-integration-design.md for schema.

To add a container profile: add entry to config.yaml container_profiles.

To add an API endpoint: add route in app.py inside create_app().
```

### Self-Healing Pattern

Health check scripts emit structured JSON status blocks:

```json
{"component": "docker", "status": "ok"}
{"component": "scheduler", "status": "error", "detail": "croniter not installed"}
{"component": "ntfy", "status": "ok"}
```

The `/debug` skill reads these and fixes problems automatically.

---

## Part 2: Container Isolation

### Container Image

```dockerfile
FROM node:22-slim
RUN apt-get update && apt-get install -y curl git python3 \
    && rm -rf /var/lib/apt/lists/*
RUN npm install -g @anthropic-ai/claude-code
RUN mkdir -p /workspace/repo
USER node
WORKDIR /workspace/repo
ENTRYPOINT ["claude"]
```

### ClaudeRunner Container Mode

When `WARREN_CONTAINER_ENABLED=true`, ClaudeRunner spawns Claude CLI inside
Docker containers via `asyncio.create_subprocess_exec("docker", "run", ...)`.

The existing `parse_stream_line()` works unchanged -- Docker passes container
stdout transparently.

Falls back to bare subprocess when containers disabled (local dev).

### Container Profiles

```yaml
container_profiles:
  interactive:
    repo_access: readwrite
    network: true
    max_runtime: 3600
    memory: 1g
  readonly:
    repo_access: readonly
    network: false
    max_runtime: 300
    memory: 512m
  writable:
    repo_access: readwrite
    network: false
    max_runtime: 600
    memory: 1g
  networked:
    repo_access: readonly
    network: true
    max_runtime: 300
    memory: 512m
```

### Mount Security

Only repo paths from `config.yaml` are mountable. Container runner validates
before spawning. Inspired by NanoClaw's allowlist model.

### Session Isolation

Each session gets its own `.claude/` dir at
`data/sessions/{session_id}/.claude/`, mounted into the container at
`/home/node/.claude/`. Same pattern as NanoClaw.

---

## Part 3: Autonomous Operations

### Scheduled Tasks

```yaml
scheduled_tasks:
  security-scan:
    schedule: "0 3 * * *"
    repo: warren
    prompt: "Run ruff check and bandit. Report any new findings."
    container_profile: readonly
    notify: [ntfy, r1]
  dependency-check:
    schedule: "0 9 * * 1"
    repo: warren
    prompt: "Check for outdated dependencies and security advisories."
    container_profile: networked
    notify: [ntfy]
  health-report:
    schedule: "*/30 * * * *"
    prompt: "Check Warren service health, recent errors, request patterns."
    container_profile: readonly
    notify: [r1]
```

Scheduler loop ticks every 30s, evaluates cron with croniter, spawns
containerized agents, stores results in SQLite, sends notifications.

### Agent Swarms

**Parallel:** N containers via asyncio.gather, then synthesizer combines.

```yaml
swarms:
  security-review:
    type: parallel
    repo: warren
    agents:
      - name: auth-reviewer
        prompt: "Review auth code."
        container_profile: readonly
      - name: owasp-scanner
        prompt: "Check OWASP top 10."
        container_profile: readonly
    synthesizer:
      prompt: "Combine findings into executive summary."
    notify: [ntfy, r1]
```

**Pipeline:** Sequential, `{previous_result}` substitution between steps.

### Notifications (ntfy.sh)

```python
async def send(self, title: str, message: str) -> None:
    async with httpx.AsyncClient() as client:
        await client.post(
            f"{self._server}/{self._topic}",
            content=message,
            headers={"Title": title},
        )
```

### Monitoring

- `GET /api/monitor/health` -- active containers, disk, errors
- `GET /api/monitor/alerts` -- from failed tasks, health anomalies
- SQLite tables: `task_runs`, `swarm_runs`, `alerts`

### Self-Improving Ops

A scheduled task that reviews its own task history:

```yaml
scheduled_tasks:
  meta-review:
    schedule: "0 9 * * 5"
    prompt: "Review this week's task results. Suggest improvements."
    container_profile: readonly
    notify: [ntfy, r1]
```

Human-in-the-loop: you approve or reject suggestions.

---

## Part 4: R1 UI

New views via command palette (240x282):

- **Task Dashboard** -- task list, status, history, "Run Now" button
- **Swarm View** -- agent progress, synthesized results
- **Monitor View** -- health indicators, alerts, resource gauges

---

## API Additions

- `GET /api/tasks` | `POST /api/tasks/{name}/trigger` | `GET /api/tasks/{name}/history`
- `GET /api/swarms` | `POST /api/swarms/{name}/run` | `GET /api/swarms/runs/{id}`
- `GET /api/monitor/health` | `GET /api/monitor/alerts`

---

## New Files

```
.claude/skills/
  setup/SKILL.md + scripts/
  customize/SKILL.md
  debug/SKILL.md
  add-notification/SKILL.md + templates
  add-scheduled-task/SKILL.md

server/src/warren/
  container.py         # Docker runner, mount security
  scheduler.py         # Cron scheduler loop
  swarm.py             # Parallel + pipeline orchestrator
  notify.py            # ntfy.sh client

server/container/
  Dockerfile           # Warren agent container image
  build.sh

server/tests/
  test_container.py
  test_scheduler.py
  test_swarm.py
  test_notify.py
  test_config.py
  test_db.py
```

## Dependencies

- `croniter` -- cron parsing
- `httpx` -- ntfy (move to prod deps)
- Docker -- container runtime on VPS
