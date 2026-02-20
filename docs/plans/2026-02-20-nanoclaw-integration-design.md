# Autonomous Operations Design (Inspired by NanoClaw)

## Summary

Add containerized execution, scheduled tasks, agent swarms, and monitoring
to Warren natively. Inspired by NanoClaw's architecture but built entirely in
Python within Warren's existing codebase. No external dependencies beyond Docker.

## Background

We studied NanoClaw's source code (github.com/qwibitai/nanoclaw) to understand
its container isolation, scheduling, and agent execution patterns. NanoClaw is a
TypeScript WhatsApp bot with no REST API -- deep integration wasn't feasible.
Instead, we're porting its best ideas into Warren natively.

**Key concepts borrowed from NanoClaw:**
- Docker containers for all agent execution (interactive + autonomous)
- Volume mount security with allowlists
- Secrets passed via environment variables (not written to disk)
- Per-session isolated `.claude/` directories
- Cron/interval/once task scheduling
- Streaming output parsed from container stdout

## Architecture

Single FastAPI process with Docker for agent isolation:

```
+----------------------------------------------------------+
|  VPS                                                     |
|                                                          |
|  +----------------------------------------------------+  |
|  |  Warren (FastAPI)                                  |  |
|  |                                                    |  |
|  |  Interactive layer:     Autonomous layer:          |  |
|  |  - R1 sessions          - Task scheduler (cron)    |  |
|  |  - SSE streaming        - Swarm orchestrator       |  |
|  |  - QR pairing           - Health monitor           |  |
|  |  - Command palette      - ntfy.sh notifications    |  |
|  |                                                    |  |
|  |  Container runner:                                 |  |
|  |  - Docker CLI subprocess management                |  |
|  |  - Volume mount security                           |  |
|  |  - Per-session isolation                           |  |
|  |                                                    |  |
|  |  /api/tasks/*  /api/swarms/*  /api/monitor/*       |  |
|  +----------------------------------------------------+  |
|       |                                                  |
|       | docker run ...                                   |
|       v                                                  |
|  +----------------------+  +----------------------+      |
|  |  Container A         |  |  Container B         |      |
|  |  claude -p "..."     |  |  claude -p "..."     |      |
|  |  /workspace/repo (ro)|  |  /workspace/repo (rw)|      |
|  +----------------------+  +----------------------+      |
|                                                          |
|  Cloudflare Tunnel                                       |
+----------------------------------------------------------+
```

## Container Isolation

All Claude execution runs in Docker containers. Warren's ClaudeRunner gains
a container mode that wraps `claude` CLI invocations in `docker run`.

### Container Image

Simpler than NanoClaw's (no Chromium/browser automation):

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

The image has Claude CLI installed. Warren passes CLI flags via `docker run`
arguments.

### How ClaudeRunner Changes

Current (bare subprocess):
```python
proc = await asyncio.create_subprocess_exec(
    "claude", "-p", message, "--output-format", "stream-json", ...
    cwd=repo_path,
)
```

New (containerized):
```python
proc = await asyncio.create_subprocess_exec(
    "docker", "run", "-i", "--rm",
    "--name", container_name,
    "-v", f"{repo_path}:/workspace/repo:ro",
    "-v", f"{session_dir}:/home/node/.claude",
    "-e", f"ANTHROPIC_API_KEY={api_key}",
    "--memory", profile.memory,
    "--network", "none" if not profile.network else "bridge",
    CONTAINER_IMAGE,
    "-p", message, "--output-format", "stream-json",
    "--dangerously-skip-permissions",
)
```

The streaming output parsing (`parse_stream_line`) is unchanged -- Docker
transparently passes container stdout through.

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

Inspired by NanoClaw's allowlist model. Only directories explicitly listed
in `config.yaml` can be mounted into containers:

```yaml
repos:
  warren:
    path: /opt/warren
  myproject:
    path: /opt/myproject
```

Only paths in `repos` are mountable. The container runner validates this
before spawning. No arbitrary host paths allowed.

### Session Isolation

Each Warren session gets its own `.claude/` directory at
`data/sessions/{session_id}/.claude/`. This is mounted into the container
at `/home/node/.claude/`, giving each session independent conversation
history. Same pattern as NanoClaw.

## Scheduled Tasks

YAML-defined recurring jobs with cron scheduling. A scheduler loop runs
alongside the existing lifecycle loop.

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

  log-analysis:
    schedule: "0 8 * * *"
    prompt: "Analyze yesterday's access logs. Flag anomalies."
    container_profile: readonly
    notify: [ntfy, r1]
```

Flow:
1. Scheduler loop ticks every 30s
2. Evaluates cron expressions against current time (croniter)
3. For due tasks, spawns a containerized Claude CLI agent
4. Captures result (the `result` event from stream-json)
5. Stores in SQLite `task_runs` table
6. Sends notifications to configured channels

## Agent Swarms

Two patterns:

### Parallel Swarm

```yaml
swarms:
  security-review:
    type: parallel
    repo: warren
    agents:
      - name: auth-reviewer
        prompt: "Review authentication and authorization code."
        container_profile: readonly
      - name: owasp-scanner
        prompt: "Check for OWASP top 10 vulnerabilities."
        container_profile: readonly
      - name: infra-reviewer
        prompt: "Review deployment, networking, secrets management."
        container_profile: readonly
    synthesizer:
      prompt: "Combine these agent reports into one executive summary."
    notify: [ntfy, r1]
```

Warren spawns N containers in parallel (asyncio.gather), collects results,
then spawns one more container with the synthesizer prompt + agent findings.

### Pipeline Swarm

```yaml
swarms:
  fix-and-test:
    type: pipeline
    repo: warren
    agents:
      - name: scanner
        prompt: "Scan for security issues."
        container_profile: readonly
      - name: fixer
        prompt: "Fix the issues found: {previous_result}"
        container_profile: writable
      - name: tester
        prompt: "Run tests to verify fixes: {previous_result}"
        container_profile: readonly
    notify: [ntfy, r1]
```

Sequential execution. Each agent's result is injected into the next
agent's prompt via `{previous_result}` substitution.

## Notifications (ntfy.sh)

Simple HTTP POST for push notifications:

```python
async def notify_ntfy(topic: str, title: str, message: str):
    async with httpx.AsyncClient() as client:
        await client.post(
            f"https://ntfy.sh/{topic}",
            content=message,
            headers={"Title": title},
        )
```

Configure in settings:
```
WARREN_NTFY_TOPIC=warren-alerts
```

Or self-host ntfy on the same VPS for privacy.

## Monitoring

### Health endpoint

`GET /api/monitor/health` returns:
- Warren service status
- Active container count
- Disk free / total
- Recent error count from task runs

### Alerts

Stored in SQLite `alerts` table. Created by:
- Failed task runs
- Health check anomalies
- Container timeout / crash

Surfaced through `GET /api/monitor/alerts` and R1 UI.

## Self-Improving Ops

A meta-review scheduled task (no new code needed):

```yaml
scheduled_tasks:
  meta-review:
    schedule: "0 9 * * 5"
    prompt: |
      Review the past week's scheduled task results stored in the database.
      Identify patterns, recurring issues, and suggest improvements to task
      schedules or prompts. Write your suggestions as a report.
    container_profile: readonly
    notify: [ntfy, r1]
```

Human-in-the-loop: you review suggestions from R1 or phone notifications.

## R1 UI (240x282)

New views via command palette:

- **Task Dashboard** -- scheduled tasks with status, last/next run, tap for
  history
- **Swarm View** -- agent progress during execution, synthesized result
- **Monitor View** -- health indicators, recent alerts, resource gauges

## Warren API Additions

### Tasks
- `GET /api/tasks` -- list scheduled task definitions and latest status
- `POST /api/tasks/{name}/trigger` -- manually trigger a task
- `GET /api/tasks/{name}/history` -- past runs and results

### Swarms
- `GET /api/swarms` -- list swarm definitions
- `POST /api/swarms/{name}/run` -- launch a swarm
- `GET /api/swarms/runs/{run_id}` -- check progress and results

### Monitor
- `GET /api/monitor/health` -- system health snapshot
- `GET /api/monitor/alerts` -- recent alerts

## New Files

```
server/src/warren/
  container.py       # Docker container runner, mount security
  scheduler.py       # Cron scheduler loop
  swarm.py           # Parallel + pipeline swarm orchestrator
  notify.py          # ntfy.sh notification client

server/container/
  Dockerfile         # Warren agent container image

server/tests/
  test_container.py
  test_scheduler.py
  test_swarm.py
  test_notify.py
  test_config.py     # Config expansion tests
  test_db.py         # DB schema extension tests
```

## Dependencies

- `croniter` -- cron expression parsing
- `httpx` -- ntfy.sh notifications (already available for tests)
- Docker -- container runtime (must be installed on VPS)
