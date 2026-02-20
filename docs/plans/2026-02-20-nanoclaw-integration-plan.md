# Warren Autonomous Operations & AI-Native Platform Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Transform Warren into an AI-native platform with containerized execution, autonomous operations, and self-extensibility. Inspired by NanoClaw's architecture.

**Architecture:** Single FastAPI process. Docker containers for Claude CLI. Cron scheduler. Parallel/pipeline swarms. ntfy.sh notifications. Claude Code skills for self-setup, customization, and debugging.

**Tech Stack:** Python 3.11, FastAPI, aiosqlite, Docker CLI (asyncio subprocess), croniter, httpx, pydantic

**Design Doc:** `docs/plans/2026-02-20-nanoclaw-integration-design.md`

---

## Phase 0: AI-Native Foundation (Skills)

Skills come first because they make everything else easier to build, deploy,
and debug. They also establish the AI-native philosophy from the start.

### Task 0a: Create /setup skill

**Files:**
- Create: `.claude/skills/setup/SKILL.md`
- Create: `.claude/skills/setup/scripts/01-check-env.sh`
- Create: `.claude/skills/setup/scripts/02-install-deps.sh`
- Create: `.claude/skills/setup/scripts/03-setup-docker.sh`
- Create: `.claude/skills/setup/scripts/04-configure.sh`
- Create: `.claude/skills/setup/scripts/05-verify.sh`

**SKILL.md** guides Claude through first-time Warren deployment on a VPS:
1. Check environment (OS, Python, Docker, node, uv)
2. Install dependencies (uv sync, npm for container image)
3. Build Docker container image
4. Configure (config.yaml, .env, systemd service, Cloudflare tunnel)
5. End-to-end verification

Each script emits structured JSON status blocks. Claude parses them and
fixes failures automatically. Only pauses for things that genuinely need
human action (API keys, domain config).

**Principle:** "Fix it. Don't tell the user to go fix it themselves."

**Step 1: Write SKILL.md**

Follow NanoClaw's setup skill as a reference for structure and tone. Adapt
for Warren's Python/FastAPI stack and Linux VPS target.

**Step 2: Write check scripts**

Each script checks one thing and outputs a JSON status block:
```bash
echo '{"component":"docker","status":"ok","version":"24.0.7"}'
```

**Step 3: Test by running /setup in the Warren repo**

Verify Claude correctly navigates the skill on a fresh checkout.

**Step 4: Commit**

```bash
git add .claude/skills/setup/
git commit -m "feat: add /setup skill for AI-guided VPS deployment"
```

### Task 0b: Create /customize skill

**Files:**
- Create: `.claude/skills/customize/SKILL.md`

Open-ended customization skill. Documents Warren's architecture, extension
points, and modification patterns so Claude can handle any request:

- Adding API endpoints
- Adding notification channels
- Changing container behavior
- Modifying R1 UI
- Adding scheduled tasks

Reference: NanoClaw's `/customize` skill pattern -- understand the request,
plan changes, implement, test.

```bash
git add .claude/skills/customize/
git commit -m "feat: add /customize skill for AI-driven extensibility"
```

### Task 0c: Create /debug skill

**Files:**
- Create: `.claude/skills/debug/SKILL.md`

Troubleshooting skill for:
- Container failures (build, startup, timeout)
- Scheduler issues (tasks not running, cron syntax)
- Session problems (SSE not streaming, auth failures)
- Networking (Cloudflare tunnel, port conflicts)

Pattern: run diagnostic commands, parse structured output, diagnose, fix.

```bash
git add .claude/skills/debug/
git commit -m "feat: add /debug skill for AI-guided troubleshooting"
```

### Task 0d: Expand CLAUDE.md with extension points

**Files:**
- Modify: `CLAUDE.md`

Add an "Extension Points" section documenting:
- How to add notification channels
- How to add scheduled tasks
- How to add container profiles
- How to add API endpoints
- Where key abstractions live

This teaches Claude how to extend Warren without needing a specific skill.

```bash
git add CLAUDE.md
git commit -m "docs: add extension points to CLAUDE.md for AI-native development"
```

---

## Phase 1: Container Image

### Task 1: Create Warren agent container Dockerfile

**Files:**
- Create: `server/container/Dockerfile`
- Create: `server/container/build.sh`

**Step 1: Create Dockerfile**

A minimal container with Claude CLI installed. No Chromium or browser
automation (NanoClaw includes these; we don't need them).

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

**Step 2: Create build script**

```bash
#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
docker build -t warren-agent:latest "$SCRIPT_DIR"
```

**Step 3: Build and verify**

Run: `cd server/container && chmod +x build.sh && ./build.sh`
Run: `docker run --rm warren-agent:latest --version`
Expected: Claude CLI version string

**Step 4: Commit**

```bash
git add server/container/
git commit -m "feat: add Warren agent container Dockerfile"
```

---

## Phase 2: Container Runner Module

### Task 2: Write container runner with mount security

**Files:**
- Create: `server/src/warren/container.py`
- Create: `server/tests/test_container.py`

**Step 1: Write failing tests**

```python
"""Tests for container runner."""

import pytest
from warren.container import (
    build_docker_args,
    validate_mount_path,
    ContainerProfile,
)


def test_validate_mount_path_allowed():
    allowed = ["/opt/warren", "/opt/myproject"]
    assert validate_mount_path("/opt/warren", allowed) is True
    assert validate_mount_path("/opt/warren/subdir", allowed) is True


def test_validate_mount_path_rejected():
    allowed = ["/opt/warren"]
    assert validate_mount_path("/etc/passwd", allowed) is False
    assert validate_mount_path("/home/user/.ssh", allowed) is False


def test_build_docker_args_readonly():
    profile = ContainerProfile(
        repo_access="readonly", network=False,
        max_runtime=300, memory="512m",
    )
    args = build_docker_args(
        repo_path="/opt/warren",
        session_dir="/data/sessions/abc/.claude",
        profile=profile,
        api_key="sk-test",
        container_name="warren-abc",
    )
    joined = " ".join(args)
    assert "--rm" in args
    assert "warren-abc" in args
    assert "/opt/warren:/workspace/repo:ro" in joined
    assert "--network" in args


def test_build_docker_args_readwrite():
    profile = ContainerProfile(
        repo_access="readwrite", network=True,
        max_runtime=3600, memory="1g",
    )
    args = build_docker_args(
        repo_path="/opt/warren",
        session_dir="/data/sessions/abc/.claude",
        profile=profile,
        api_key="sk-test",
        container_name="warren-abc",
    )
    joined = " ".join(args)
    assert "/opt/warren:/workspace/repo" in joined
    # No :ro suffix
    assert ":ro" not in [a for a in args if "/workspace/repo" in a][0]
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_container.py -v`
Expected: FAIL -- ModuleNotFoundError

**Step 3: Implement container.py**

Core functions:
- `validate_mount_path(path, allowed_roots)` -- security check
- `build_docker_args(...)` -- construct docker run argument list
- `run_in_container(...)` -- spawn Docker container via asyncio subprocess
- `stop_container(name)` -- graceful stop

Uses `asyncio.create_subprocess_exec("docker", "run", ...)` -- same pattern
as current ClaudeRunner but targeting Docker instead of bare claude CLI.

**Step 4: Run tests, verify pass**

Run: `cd server && uv run pytest tests/test_container.py -v`

**Step 5: Commit**

```bash
git add server/src/warren/container.py server/tests/test_container.py
git commit -m "feat: add container runner with mount security"
```

---

## Phase 3: Config Expansion

### Task 3: Add config models for container profiles, tasks, swarms

**Files:**
- Modify: `server/src/warren/config.py`
- Create: `server/tests/test_config.py`

**Step 1: Write failing tests**

Test loading config with `scheduled_tasks`, `container_profiles`, and
`swarms` sections. Also test backwards compatibility (existing configs
without new fields still load).

**Step 2: Add pydantic models**

New models: `ContainerProfileConfig`, `ScheduledTaskConfig`,
`SwarmAgentConfig`, `SwarmSynthesizerConfig`, `SwarmConfig`.

Add fields to `WarrenConfig`:
```python
container_profiles: dict[str, ContainerProfileConfig] = {}
scheduled_tasks: dict[str, ScheduledTaskConfig] = {}
swarms: dict[str, SwarmConfig] = {}
```

**Step 3: Run all tests, commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: config models for container profiles, tasks, swarms"
```

---

## Phase 4: Settings + Dependencies

### Task 4: Add container and notification settings

**Files:**
- Modify: `server/src/warren/config.py`

Add to Settings:
```python
container_image: str = "warren-agent:latest"
container_enabled: bool = False
data_dir: str = "data"
ntfy_topic: str = ""
ntfy_server: str = "https://ntfy.sh"
```

```bash
git add server/src/warren/config.py
git commit -m "feat: add container and notification settings"
```

### Task 5: Add croniter dependency

Run: `cd server && uv add croniter`

```bash
git add server/pyproject.toml server/uv.lock
git commit -m "deps: add croniter for cron expression parsing"
```

---

## Phase 5: Database Schema Extensions

### Task 6: Add task_runs, swarm_runs, alerts tables

**Files:**
- Modify: `server/src/warren/db.py`
- Create: `server/tests/test_db.py`

Add three new tables to `initialize()`. Add CRUD methods:
- `create_task_run`, `get_task_run`, `complete_task_run`, `list_task_runs`
- `create_swarm_run`, `get_swarm_run`, `complete_swarm_run`
- `create_alert`, `list_alerts`

TDD: write tests first, then implement.

```bash
git add server/src/warren/db.py server/tests/test_db.py
git commit -m "feat: add task_runs, swarm_runs, alerts DB tables"
```

---

## Phase 6: Notification Client

### Task 7: Build ntfy.sh notification client

**Files:**
- Create: `server/src/warren/notify.py`
- Create: `server/tests/test_notify.py`

Simple async client: `NtfyClient(server, topic)` with `send(title, message)`.
Skips silently when topic is empty (notifications disabled).

```bash
git add server/src/warren/notify.py server/tests/test_notify.py
git commit -m "feat: add ntfy.sh notification client"
```

---

## Phase 7: Task Scheduler

### Task 8: Build cron-based task scheduler

**Files:**
- Create: `server/src/warren/scheduler.py`
- Create: `server/tests/test_scheduler.py`

`should_run_now(task, now, last_run)` -- evaluates cron with croniter.
`TaskScheduler` -- holds task state, ticks every 30s, dispatches due tasks.
`scheduler_loop(...)` -- async background loop (like lifecycle_loop).

Dispatch = spawn containerized Claude CLI, capture result, store in DB,
send notification.

```bash
git add server/src/warren/scheduler.py server/tests/test_scheduler.py
git commit -m "feat: add cron-based task scheduler"
```

---

## Phase 8: Swarm Orchestrator

### Task 9: Build parallel + pipeline swarm orchestrator

**Files:**
- Create: `server/src/warren/swarm.py`
- Create: `server/tests/test_swarm.py`

`ParallelSwarm` -- asyncio.gather on N container runs, then synthesizer.
`PipelineSwarm` -- sequential loop, `{previous_result}` substitution.

Error handling: partial failures produce partial results, not crashes.

```bash
git add server/src/warren/swarm.py server/tests/test_swarm.py
git commit -m "feat: add parallel and pipeline swarm orchestrator"
```

---

## Phase 9: API Endpoints

### Task 10: Add /api/tasks endpoints

- `GET /api/tasks` -- task definitions + latest run status
- `POST /api/tasks/{name}/trigger` -- manually run a task
- `GET /api/tasks/{name}/history` -- past runs

### Task 11: Add /api/swarms endpoints

- `GET /api/swarms` -- swarm definitions
- `POST /api/swarms/{name}/run` -- launch a swarm
- `GET /api/swarms/runs/{run_id}` -- progress and results

### Task 12: Add /api/monitor endpoints

- `GET /api/monitor/health` -- system health (active containers, disk, errors)
- `GET /api/monitor/alerts` -- recent alerts

### Task 13: Wire scheduler + notifications into lifespan

Start scheduler loop alongside lifecycle loop.
Initialize NtfyClient in app.state.
Pass notification callback to scheduler.

**Commit after each task (10, 11, 12, 13).**

---

## Phase 10: Container Mode for ClaudeRunner

### Task 14: Add container mode to ClaudeRunner

When `container_enabled=True`, ClaudeRunner uses `container.run_in_container()`
instead of bare subprocess. Per-session `.claude/` directories at
`{data_dir}/sessions/{session_id}/.claude/`.

Falls back to bare subprocess when disabled (local dev).

Both modes tested.

```bash
git commit -m "feat: container mode for ClaudeRunner"
```

---

## Phase 11: R1 UI

### Task 15: Task dashboard view
### Task 16: Swarm view
### Task 17: Monitor view

New 240x282 views accessible from the command palette.

---

## Phase 12: Self-Improving Ops

### Task 18: Meta-review task example

Config-only: document a weekly meta-review scheduled task that reviews
past task results and suggests improvements.

---

## Dependency Graph

```
Tasks 0a-0d (Skills + CLAUDE.md) -- can be done independently, no deps
  |
Task 1 (Dockerfile)
  |
Task 2 (Container runner)
  |
Task 3 (Config) + Task 4 (Settings) + Task 5 (croniter)
  |
Task 6 (DB schema)
  |
Task 7 (ntfy) + Task 8 (Scheduler) + Task 9 (Swarms)
  |
Tasks 10-13 (API + wiring)
  |
Task 14 (ClaudeRunner container mode)
  |
Tasks 15-17 (R1 UI)
  |
Task 18 (Self-improving ops)
```

## Notes

- **Phase 0 (skills) has no code dependencies** -- can start immediately, in
  parallel with infrastructure work. Skills are documentation + scripts, not
  Warren server code.
- `WARREN_CONTAINER_ENABLED=false` is default -- existing deploys unaffected.
- Docker must be installed; `docker` available to the Warren process user.
- Build image first: `cd server/container && ./build.sh`
- Add httpx to prod dependencies (currently dev-only).
- The `/setup` skill itself guides through Docker installation, image building,
  and service configuration -- so deploying the infrastructure becomes
  AI-assisted from day one.
