# NanoClaw Integration Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Integrate NanoClaw as Warren's autonomous backend for containerized agent execution, scheduled tasks, multi-agent swarms, and monitoring.

**Architecture:** Sidecar deployment on the same VPS. Warren is the control plane (R1 + API). NanoClaw is the execution layer (containers, Agent SDK, WhatsApp). Warren calls NanoClaw's REST API internally. All Claude execution (interactive and autonomous) runs in containers.

**Tech Stack:** Python 3.11, FastAPI, aiosqlite, httpx (NanoClaw client), croniter (cron parsing), pydantic, NanoClaw REST API, Claude Agent SDK (via NanoClaw)

**Design Doc:** `docs/plans/2026-02-20-nanoclaw-integration-design.md`

---

## Phase 1: NanoClaw Deployment & API Discovery

This phase is manual VPS work, not code changes. Document before proceeding.

### Task 1: Deploy NanoClaw on VPS

**Steps:**
1. SSH into the VPS
2. Clone NanoClaw repo alongside Warren
3. Run `claude` in the NanoClaw directory to trigger `/setup`
4. Verify NanoClaw is running and its REST API is accessible on localhost
5. Document: what port does it listen on? What endpoints are available? What auth does it use?

**Artifact:** Create `docs/nanoclaw-api-notes.md` with discovered API surface

### Task 2: Map NanoClaw API Surface

**Steps:**
1. Explore NanoClaw's REST API — list all endpoints, request/response shapes
2. Test container creation: how do you spawn a containerized agent via API?
3. Test task scheduling: how does NanoClaw's built-in scheduler work? Can Warren drive it externally?
4. Test WhatsApp notifications: what API call sends a message to a WhatsApp group?
5. Document everything in `docs/nanoclaw-api-notes.md`

**This task blocks all subsequent work.** The exact implementation details below assume a REST API that supports container creation, agent execution, and notification. Adjust based on what's actually available.

---

## Phase 2: NanoClaw Client Module

Build a thin async client in Warren that wraps NanoClaw's REST API.

### Task 3: Write failing tests for NanoClaw client

**Files:**
- Create: `server/tests/test_nanoclaw.py`
- Create: `server/src/warren/nanoclaw.py`

**Step 1: Write the failing test**

```python
"""Tests for NanoClaw client."""

import pytest
from unittest.mock import AsyncMock, patch

from warren.nanoclaw import NanoClawClient


@pytest.fixture
def client():
    return NanoClawClient(base_url="http://localhost:9000")


@pytest.mark.asyncio
async def test_health_check(client):
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {"status": "ok"}
        result = await client.health()
        assert result == {"status": "ok"}


@pytest.mark.asyncio
async def test_run_agent(client):
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "run_id": "abc123",
            "status": "running",
        }
        result = await client.run_agent(
            prompt="Check for security issues",
            repo_path="/opt/warren",
            container_profile="readonly",
        )
        assert result["run_id"] == "abc123"
        assert result["status"] == "running"


@pytest.mark.asyncio
async def test_get_run_result(client):
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "run_id": "abc123",
            "status": "completed",
            "result": "No issues found.",
        }
        result = await client.get_run("abc123")
        assert result["status"] == "completed"
        assert result["result"] == "No issues found."


@pytest.mark.asyncio
async def test_send_notification(client):
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value.status_code = 200
        result = await client.notify(
            channel="whatsapp",
            message="Security scan complete: no issues.",
        )
        # Should not raise
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_nanoclaw.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'warren.nanoclaw'`

**Step 3: Write minimal implementation**

NOTE: The exact API paths below are placeholders. Replace with actual NanoClaw API paths discovered in Task 2.

```python
"""NanoClaw REST API client."""

from __future__ import annotations

import httpx


class NanoClawClient:
    """Async client for NanoClaw's REST API."""

    def __init__(self, base_url: str, api_key: str = ""):
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    async def health(self) -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self._base_url}/health",
                headers=self._headers(),
            )
            resp.raise_for_status()
            return resp.json()

    async def run_agent(
        self,
        prompt: str,
        repo_path: str,
        container_profile: str = "readonly",
    ) -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self._base_url}/agents/run",
                headers=self._headers(),
                json={
                    "prompt": prompt,
                    "repo_path": repo_path,
                    "container_profile": container_profile,
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def get_run(self, run_id: str) -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self._base_url}/agents/runs/{run_id}",
                headers=self._headers(),
            )
            resp.raise_for_status()
            return resp.json()

    async def notify(self, channel: str, message: str) -> None:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self._base_url}/notify",
                headers=self._headers(),
                json={"channel": channel, "message": message},
            )
            resp.raise_for_status()
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_nanoclaw.py -v`
Expected: PASS (all 4 tests)

**Step 5: Commit**

```bash
git add server/src/warren/nanoclaw.py server/tests/test_nanoclaw.py
git commit -m "feat: add NanoClaw REST API client with tests"
```

---

## Phase 3: Config Expansion

Add container profiles, scheduled tasks, and swarm definitions to Warren's config.

### Task 4: Add config models for NanoClaw features

**Files:**
- Modify: `server/src/warren/config.py`
- Modify: `server/tests/test_app.py` (update fixture if needed)

**Step 1: Write failing test**

Create `server/tests/test_config.py`:

```python
"""Tests for expanded config loading."""

import pytest
import yaml

from warren.config import load_config


def test_load_config_with_scheduled_tasks(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"warren": {"path": "/opt/warren"}},
        "scheduled_tasks": {
            "security-scan": {
                "schedule": "0 3 * * *",
                "repo": "warren",
                "prompt": "Run ruff check.",
                "container_profile": "readonly",
                "notify": ["whatsapp", "r1"],
            },
        },
        "container_profiles": {
            "readonly": {
                "repo_access": "readonly",
                "network": False,
                "max_runtime": 300,
                "memory": "512m",
            },
        },
    }))
    config = load_config(str(config_file))
    assert "security-scan" in config.scheduled_tasks
    task = config.scheduled_tasks["security-scan"]
    assert task.schedule == "0 3 * * *"
    assert task.repo == "warren"
    assert task.notify == ["whatsapp", "r1"]
    assert "readonly" in config.container_profiles
    assert config.container_profiles["readonly"].network is False


def test_load_config_with_swarms(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"warren": {"path": "/opt/warren"}},
        "swarms": {
            "security-review": {
                "type": "parallel",
                "agents": [
                    {
                        "name": "auth-reviewer",
                        "prompt": "Review auth code.",
                        "container_profile": "readonly",
                    },
                ],
                "synthesizer": {
                    "prompt": "Combine findings.",
                },
                "notify": ["r1"],
            },
        },
    }))
    config = load_config(str(config_file))
    assert "security-review" in config.swarms
    swarm = config.swarms["security-review"]
    assert swarm.type == "parallel"
    assert len(swarm.agents) == 1
    assert swarm.agents[0].name == "auth-reviewer"
    assert swarm.synthesizer.prompt == "Combine findings."


def test_load_config_backwards_compatible(tmp_path):
    """Existing configs without new fields should still load."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp/test"}},
    }))
    config = load_config(str(config_file))
    assert config.scheduled_tasks == {}
    assert config.container_profiles == {}
    assert config.swarms == {}
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: FAIL — `AttributeError: 'WarrenConfig' object has no attribute 'scheduled_tasks'`

**Step 3: Add models to config.py**

Add to `server/src/warren/config.py` (after existing models, before `WarrenConfig`):

```python
class ContainerProfileConfig(BaseModel):
    repo_access: str = "readonly"  # readonly | readwrite
    network: bool = False
    max_runtime: int = 300  # seconds
    memory: str = "512m"


class ScheduledTaskConfig(BaseModel):
    schedule: str  # cron expression
    repo: str = ""
    prompt: str
    container_profile: str = "readonly"
    notify: list[str] = []


class SwarmAgentConfig(BaseModel):
    name: str
    prompt: str
    container_profile: str = "readonly"


class SwarmSynthesizerConfig(BaseModel):
    prompt: str


class SwarmConfig(BaseModel):
    type: str = "parallel"  # parallel | pipeline
    agents: list[SwarmAgentConfig] = []
    synthesizer: SwarmSynthesizerConfig | None = None
    notify: list[str] = []
```

Add fields to `WarrenConfig`:

```python
class WarrenConfig(BaseModel):
    repos: dict[str, RepoConfig] = {}
    commands: CommandsConfig = CommandsConfig()
    max_concurrent_sessions: int = 4
    idle_timeout_minutes: int = 10
    suspend_timeout_hours: int = 2
    cleanup_days: int = 7
    container_profiles: dict[str, ContainerProfileConfig] = {}
    scheduled_tasks: dict[str, ScheduledTaskConfig] = {}
    swarms: dict[str, SwarmConfig] = {}
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: PASS (all 3 tests)

**Step 5: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All existing tests still pass (backwards compatible)

**Step 6: Commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: add config models for container profiles, scheduled tasks, swarms"
```

---

## Phase 4: NanoClaw Settings

Add NanoClaw connection settings to Warren's environment config.

### Task 5: Add NanoClaw settings

**Files:**
- Modify: `server/src/warren/config.py`

**Step 1: Add to Settings class**

```python
class Settings(BaseSettings):
    model_config = {"env_prefix": "WARREN_"}

    host: str = "0.0.0.0"
    port: int = 4030
    claude_bin: str = "claude"
    db: str = "warren.db"
    config: str = "config.yaml"
    anthropic_api_key: str = ""
    admin_token: str = ""
    nanoclaw_url: str = "http://localhost:9000"
    nanoclaw_api_key: str = ""
```

**Step 2: Commit**

```bash
git add server/src/warren/config.py
git commit -m "feat: add NanoClaw connection settings"
```

---

## Phase 5: Database Schema Extensions

Add tables for task runs, swarm runs, and alerts.

### Task 6: Add task_runs and swarm_runs tables

**Files:**
- Modify: `server/src/warren/db.py`
- Create: `server/tests/test_db.py`

**Step 1: Write failing test**

```python
"""Tests for database task and swarm run storage."""

import pytest

from warren.db import Database


@pytest.fixture
async def db(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    await database.initialize()
    yield database
    await database.close()


@pytest.mark.asyncio
async def test_create_and_get_task_run(db):
    run = await db.create_task_run(
        task_name="security-scan",
        status="running",
    )
    assert run["task_name"] == "security-scan"
    assert run["status"] == "running"
    assert "id" in run

    fetched = await db.get_task_run(run["id"])
    assert fetched["task_name"] == "security-scan"


@pytest.mark.asyncio
async def test_complete_task_run(db):
    run = await db.create_task_run(task_name="security-scan", status="running")
    await db.complete_task_run(run["id"], status="completed", result="No issues.")
    fetched = await db.get_task_run(run["id"])
    assert fetched["status"] == "completed"
    assert fetched["result"] == "No issues."


@pytest.mark.asyncio
async def test_list_task_runs(db):
    await db.create_task_run(task_name="scan-a", status="completed")
    await db.create_task_run(task_name="scan-b", status="completed")
    runs = await db.list_task_runs(limit=10)
    assert len(runs) == 2


@pytest.mark.asyncio
async def test_create_and_get_swarm_run(db):
    run = await db.create_swarm_run(
        swarm_name="security-review",
        status="running",
    )
    assert run["swarm_name"] == "security-review"
    fetched = await db.get_swarm_run(run["id"])
    assert fetched is not None


@pytest.mark.asyncio
async def test_create_alert(db):
    alert = await db.create_alert(
        source="health-report",
        level="warning",
        message="Disk usage at 85%",
    )
    assert alert["level"] == "warning"
    alerts = await db.list_alerts(limit=10)
    assert len(alerts) == 1
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_db.py -v`
Expected: FAIL — `AttributeError: 'Database' object has no attribute 'create_task_run'`

**Step 3: Add schema and methods to db.py**

Add to `initialize()` after existing CREATE TABLE statements:

```sql
CREATE TABLE IF NOT EXISTS task_runs (
    id TEXT PRIMARY KEY,
    task_name TEXT NOT NULL,
    status TEXT DEFAULT 'running',
    result TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS swarm_runs (
    id TEXT PRIMARY KEY,
    swarm_name TEXT NOT NULL,
    status TEXT DEFAULT 'running',
    result TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

Add methods to `Database` class:

```python
import uuid

# -- Task Runs --

async def create_task_run(self, task_name: str, status: str = "running") -> dict:
    run_id = uuid.uuid4().hex
    now = self._now()
    await self._db.execute(
        "INSERT INTO task_runs (id, task_name, status, started_at) VALUES (?, ?, ?, ?)",
        (run_id, task_name, status, now),
    )
    await self._db.commit()
    return {"id": run_id, "task_name": task_name, "status": status, "started_at": now}

async def get_task_run(self, run_id: str) -> dict | None:
    cursor = await self._db.execute("SELECT * FROM task_runs WHERE id = ?", (run_id,))
    row = await cursor.fetchone()
    return dict(row) if row else None

async def complete_task_run(self, run_id: str, status: str, result: str) -> None:
    await self._db.execute(
        "UPDATE task_runs SET status = ?, result = ?, completed_at = ? WHERE id = ?",
        (status, result, self._now(), run_id),
    )
    await self._db.commit()

async def list_task_runs(self, task_name: str | None = None, limit: int = 20) -> list[dict]:
    if task_name:
        cursor = await self._db.execute(
            "SELECT * FROM task_runs WHERE task_name = ? ORDER BY started_at DESC LIMIT ?",
            (task_name, limit),
        )
    else:
        cursor = await self._db.execute(
            "SELECT * FROM task_runs ORDER BY started_at DESC LIMIT ?", (limit,)
        )
    return [dict(r) for r in await cursor.fetchall()]

# -- Swarm Runs --

async def create_swarm_run(self, swarm_name: str, status: str = "running") -> dict:
    run_id = uuid.uuid4().hex
    now = self._now()
    await self._db.execute(
        "INSERT INTO swarm_runs (id, swarm_name, status, started_at) VALUES (?, ?, ?, ?)",
        (run_id, swarm_name, status, now),
    )
    await self._db.commit()
    return {"id": run_id, "swarm_name": swarm_name, "status": status, "started_at": now}

async def get_swarm_run(self, run_id: str) -> dict | None:
    cursor = await self._db.execute("SELECT * FROM swarm_runs WHERE id = ?", (run_id,))
    row = await cursor.fetchone()
    return dict(row) if row else None

async def complete_swarm_run(self, run_id: str, status: str, result: str) -> None:
    await self._db.execute(
        "UPDATE swarm_runs SET status = ?, result = ?, completed_at = ? WHERE id = ?",
        (status, result, self._now(), run_id),
    )
    await self._db.commit()

# -- Alerts --

async def create_alert(self, source: str, level: str, message: str) -> dict:
    now = self._now()
    cursor = await self._db.execute(
        "INSERT INTO alerts (source, level, message, created_at) VALUES (?, ?, ?, ?)",
        (source, level, message, now),
    )
    await self._db.commit()
    return {"id": cursor.lastrowid, "source": source, "level": level,
            "message": message, "created_at": now}

async def list_alerts(self, limit: int = 20) -> list[dict]:
    cursor = await self._db.execute(
        "SELECT * FROM alerts ORDER BY created_at DESC LIMIT ?", (limit,)
    )
    return [dict(r) for r in await cursor.fetchall()]
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_db.py -v`
Expected: PASS (all 5 tests)

**Step 5: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All pass

**Step 6: Commit**

```bash
git add server/src/warren/db.py server/tests/test_db.py
git commit -m "feat: add task_runs, swarm_runs, alerts tables to DB"
```

---

## Phase 6: Task Scheduler

Background loop that evaluates cron expressions and dispatches tasks to NanoClaw.

### Task 7: Add croniter dependency

**Step 1: Add dependency**

Run: `cd server && uv add croniter`

**Step 2: Commit**

```bash
git add server/pyproject.toml server/uv.lock
git commit -m "deps: add croniter for cron expression parsing"
```

### Task 8: Build task scheduler

**Files:**
- Create: `server/src/warren/scheduler.py`
- Create: `server/tests/test_scheduler.py`

**Step 1: Write failing test**

```python
"""Tests for task scheduler."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from warren.config import ScheduledTaskConfig
from warren.scheduler import should_run_now, TaskScheduler


def test_should_run_now_matching():
    """Task with schedule '* * * * *' should always be ready."""
    task = ScheduledTaskConfig(
        schedule="* * * * *",
        prompt="test",
    )
    now = datetime(2026, 2, 20, 12, 0, 0, tzinfo=timezone.utc)
    assert should_run_now(task, now, last_run=None) is True


def test_should_run_now_already_ran():
    """Task should not run again within the same minute."""
    task = ScheduledTaskConfig(
        schedule="* * * * *",
        prompt="test",
    )
    now = datetime(2026, 2, 20, 12, 0, 30, tzinfo=timezone.utc)
    last_run = datetime(2026, 2, 20, 12, 0, 0, tzinfo=timezone.utc)
    assert should_run_now(task, now, last_run=last_run) is False


def test_should_run_now_not_matching():
    """Task with schedule for 3am should not run at noon."""
    task = ScheduledTaskConfig(
        schedule="0 3 * * *",
        prompt="test",
    )
    now = datetime(2026, 2, 20, 12, 0, 0, tzinfo=timezone.utc)
    assert should_run_now(task, now, last_run=None) is False


@pytest.mark.asyncio
async def test_scheduler_dispatches_task():
    """Scheduler should call NanoClaw when a task is due."""
    mock_nanoclaw = AsyncMock()
    mock_nanoclaw.run_agent.return_value = {"run_id": "abc", "status": "running"}
    mock_nanoclaw.get_run.return_value = {"run_id": "abc", "status": "completed", "result": "OK"}

    mock_db = AsyncMock()
    mock_db.create_task_run.return_value = {"id": "run1", "task_name": "test", "status": "running"}

    tasks = {
        "test-task": ScheduledTaskConfig(
            schedule="* * * * *",
            prompt="Run tests",
            repo="warren",
            container_profile="readonly",
        ),
    }
    repos = {"warren": MagicMock(path="/opt/warren")}

    scheduler = TaskScheduler(
        tasks=tasks,
        repos=repos,
        nanoclaw=mock_nanoclaw,
        db=mock_db,
    )

    await scheduler.tick()

    mock_nanoclaw.run_agent.assert_called_once()
    mock_db.create_task_run.assert_called_once_with(
        task_name="test-task", status="running",
    )
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_scheduler.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'warren.scheduler'`

**Step 3: Implement scheduler**

```python
"""Task scheduler — evaluates cron expressions and dispatches to NanoClaw."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from croniter import croniter

from warren.config import ScheduledTaskConfig, RepoConfig
from warren.db import Database
from warren.nanoclaw import NanoClawClient

logger = logging.getLogger(__name__)


def should_run_now(
    task: ScheduledTaskConfig,
    now: datetime,
    last_run: datetime | None,
) -> bool:
    """Check if a task's cron schedule matches the current minute."""
    cron = croniter(task.schedule, now)
    prev = cron.get_prev(datetime)
    # Task is due if the previous cron tick is within the current minute
    # and we haven't run since that tick
    if last_run and last_run >= prev:
        return False
    # Check that we're within 60s of the scheduled time
    diff = (now - prev).total_seconds()
    return diff < 60


class TaskScheduler:
    """Evaluates scheduled tasks and dispatches them to NanoClaw."""

    def __init__(
        self,
        tasks: dict[str, ScheduledTaskConfig],
        repos: dict[str, RepoConfig],
        nanoclaw: NanoClawClient,
        db: Database,
        notify_callback=None,
    ):
        self._tasks = tasks
        self._repos = repos
        self._nanoclaw = nanoclaw
        self._db = db
        self._notify = notify_callback
        self._last_runs: dict[str, datetime] = {}

    async def tick(self) -> None:
        """Check all tasks and dispatch any that are due."""
        now = datetime.now(timezone.utc)
        for name, task in self._tasks.items():
            last_run = self._last_runs.get(name)
            if should_run_now(task, now, last_run):
                await self._dispatch(name, task)
                self._last_runs[name] = now

    async def _dispatch(self, name: str, task: ScheduledTaskConfig) -> None:
        """Dispatch a single task to NanoClaw."""
        logger.info("Dispatching scheduled task: %s", name)
        repo_path = self._repos[task.repo].path if task.repo else ""

        run = await self._db.create_task_run(task_name=name, status="running")

        try:
            result = await self._nanoclaw.run_agent(
                prompt=task.prompt,
                repo_path=repo_path,
                container_profile=task.container_profile,
            )
            # Poll for completion (simplistic — improve with async polling)
            run_id = result.get("run_id", "")
            agent_result = await self._nanoclaw.get_run(run_id)
            await self._db.complete_task_run(
                run["id"],
                status=agent_result.get("status", "completed"),
                result=agent_result.get("result", ""),
            )

            if self._notify and task.notify:
                for channel in task.notify:
                    await self._notify(channel, f"[{name}] {agent_result.get('result', '')}")

        except Exception:
            logger.exception("Scheduled task %s failed", name)
            await self._db.complete_task_run(run["id"], status="failed", result="dispatch error")


async def scheduler_loop(
    tasks: dict[str, ScheduledTaskConfig],
    repos: dict[str, RepoConfig],
    nanoclaw: NanoClawClient,
    db: Database,
    interval: int = 30,
    notify_callback=None,
) -> None:
    """Run the scheduler on a loop. Intended as a background task."""
    scheduler = TaskScheduler(
        tasks=tasks, repos=repos, nanoclaw=nanoclaw, db=db,
        notify_callback=notify_callback,
    )
    while True:
        try:
            await scheduler.tick()
        except Exception:
            logger.exception("Scheduler tick failed")
        await asyncio.sleep(interval)
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_scheduler.py -v`
Expected: PASS (all 4 tests)

**Step 5: Commit**

```bash
git add server/src/warren/scheduler.py server/tests/test_scheduler.py
git commit -m "feat: add task scheduler with cron evaluation and NanoClaw dispatch"
```

---

## Phase 7: Tasks API Endpoints

### Task 9: Add /api/tasks endpoints to Warren

**Files:**
- Modify: `server/src/warren/app.py`
- Modify: `server/tests/test_app.py`

**Step 1: Write failing tests**

Add to `server/tests/test_app.py`:

```python
@pytest.mark.asyncio
async def test_list_tasks(client):
    """GET /api/tasks returns scheduled task definitions."""
    resp = await client.get("/api/tasks", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    # Config has no scheduled tasks by default
    assert resp.json() == {}


@pytest.mark.asyncio
async def test_trigger_task_not_found(client):
    """POST /api/tasks/nonexistent/trigger returns 404."""
    resp = await client.post("/api/tasks/nonexistent/trigger", headers=AUTH_HEADERS)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_task_history_empty(client):
    """GET /api/tasks/any/history returns empty list when no runs."""
    resp = await client.get("/api/tasks/any/history", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    assert resp.json() == []
```

Note: `AUTH_HEADERS` needs a valid device token. Check how existing tests handle auth — they may need a fixture that creates a device token first.

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_app.py::test_list_tasks -v`
Expected: FAIL — 404 (route doesn't exist)

**Step 3: Add endpoints to app.py**

Add inside `create_app()`, after existing endpoints:

```python
# -- Tasks API --

@app.get("/api/tasks")
async def list_tasks(
    request: Request,
    _token: str = Depends(require_auth),
):
    config = request.app.state.config
    return {
        name: {
            "schedule": t.schedule,
            "repo": t.repo,
            "prompt": t.prompt,
            "container_profile": t.container_profile,
            "notify": t.notify,
        }
        for name, t in config.scheduled_tasks.items()
    }

@app.post("/api/tasks/{task_name}/trigger")
async def trigger_task(
    task_name: str,
    request: Request,
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    config = request.app.state.config
    if task_name not in config.scheduled_tasks:
        raise HTTPException(status_code=404, detail=f"Unknown task: {task_name}")

    task = config.scheduled_tasks[task_name]
    nanoclaw: NanoClawClient = request.app.state.nanoclaw
    repo_path = config.repos[task.repo].path if task.repo else ""

    run = await db.create_task_run(task_name=task_name, status="running")

    async def _run():
        try:
            result = await nanoclaw.run_agent(
                prompt=task.prompt,
                repo_path=repo_path,
                container_profile=task.container_profile,
            )
            agent_result = await nanoclaw.get_run(result.get("run_id", ""))
            await db.complete_task_run(
                run["id"],
                status=agent_result.get("status", "completed"),
                result=agent_result.get("result", ""),
            )
        except Exception as e:
            logger.exception("Task trigger failed: %s", task_name)
            await db.complete_task_run(run["id"], status="failed", result=str(e))

    asyncio.create_task(_run())
    return {"run_id": run["id"], "task_name": task_name, "status": "running"}

@app.get("/api/tasks/{task_name}/history")
async def task_history(
    task_name: str,
    limit: int = Query(default=20, ge=1, le=100),
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    runs = await db.list_task_runs(task_name=task_name, limit=limit)
    return runs
```

Also add NanoClaw client initialization in lifespan:

```python
from warren.nanoclaw import NanoClawClient

# In lifespan, after runner initialization:
app.state.nanoclaw = NanoClawClient(
    base_url=settings.nanoclaw_url,
    api_key=settings.nanoclaw_api_key,
)
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_app.py -v`
Expected: All pass

**Step 5: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: add /api/tasks endpoints for scheduled task management"
```

---

## Phase 8: Swarm Orchestrator

### Task 10: Build parallel swarm orchestrator

**Files:**
- Create: `server/src/warren/swarm.py`
- Create: `server/tests/test_swarm.py`

**Step 1: Write failing test**

```python
"""Tests for swarm orchestrator."""

from unittest.mock import AsyncMock

import pytest

from warren.config import SwarmConfig, SwarmAgentConfig, SwarmSynthesizerConfig
from warren.swarm import ParallelSwarm


@pytest.mark.asyncio
async def test_parallel_swarm_runs_agents_concurrently():
    mock_nanoclaw = AsyncMock()
    mock_nanoclaw.run_agent.return_value = {"run_id": "r1", "status": "running"}
    mock_nanoclaw.get_run.return_value = {
        "run_id": "r1",
        "status": "completed",
        "result": "Finding: all good.",
    }

    config = SwarmConfig(
        type="parallel",
        agents=[
            SwarmAgentConfig(name="agent-a", prompt="Check A", container_profile="readonly"),
            SwarmAgentConfig(name="agent-b", prompt="Check B", container_profile="readonly"),
        ],
        synthesizer=SwarmSynthesizerConfig(prompt="Combine findings."),
    )

    swarm = ParallelSwarm(config=config, nanoclaw=mock_nanoclaw, repo_path="/opt/warren")
    result = await swarm.run()

    assert mock_nanoclaw.run_agent.call_count == 3  # 2 agents + 1 synthesizer
    assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_parallel_swarm_handles_agent_failure():
    mock_nanoclaw = AsyncMock()
    mock_nanoclaw.run_agent.side_effect = [
        {"run_id": "r1", "status": "running"},
        Exception("agent failed"),
    ]
    mock_nanoclaw.get_run.return_value = {
        "run_id": "r1",
        "status": "completed",
        "result": "Partial result.",
    }

    config = SwarmConfig(
        type="parallel",
        agents=[
            SwarmAgentConfig(name="agent-a", prompt="Check A"),
            SwarmAgentConfig(name="agent-b", prompt="Check B"),
        ],
        synthesizer=SwarmSynthesizerConfig(prompt="Combine."),
    )

    swarm = ParallelSwarm(config=config, nanoclaw=mock_nanoclaw, repo_path="/opt/warren")
    result = await swarm.run()

    # Should still complete with partial results
    assert result["status"] in ("completed", "partial")
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_swarm.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Implement parallel swarm**

```python
"""Swarm orchestrator — parallel and pipeline multi-agent workflows."""

from __future__ import annotations

import asyncio
import logging

from warren.config import SwarmConfig
from warren.nanoclaw import NanoClawClient

logger = logging.getLogger(__name__)


class ParallelSwarm:
    """Run multiple agents in parallel, then synthesize results."""

    def __init__(
        self,
        config: SwarmConfig,
        nanoclaw: NanoClawClient,
        repo_path: str,
    ):
        self._config = config
        self._nanoclaw = nanoclaw
        self._repo_path = repo_path

    async def _run_agent(self, name: str, prompt: str, profile: str) -> dict:
        """Run a single agent and return its result."""
        try:
            resp = await self._nanoclaw.run_agent(
                prompt=prompt,
                repo_path=self._repo_path,
                container_profile=profile,
            )
            result = await self._nanoclaw.get_run(resp.get("run_id", ""))
            return {"name": name, "status": "completed", "result": result.get("result", "")}
        except Exception as e:
            logger.exception("Swarm agent %s failed", name)
            return {"name": name, "status": "failed", "error": str(e)}

    async def run(self) -> dict:
        """Execute the parallel swarm."""
        # Run all agents concurrently
        tasks = [
            self._run_agent(agent.name, agent.prompt, agent.container_profile)
            for agent in self._config.agents
        ]
        agent_results = await asyncio.gather(*tasks)

        # Synthesize
        if self._config.synthesizer:
            findings = "\n\n".join(
                f"## {r['name']}\n{r.get('result', r.get('error', 'no output'))}"
                for r in agent_results
            )
            synth_prompt = (
                f"{self._config.synthesizer.prompt}\n\n"
                f"Agent findings:\n{findings}"
            )
            try:
                resp = await self._nanoclaw.run_agent(
                    prompt=synth_prompt,
                    repo_path=self._repo_path,
                    container_profile="readonly",
                )
                synth_result = await self._nanoclaw.get_run(resp.get("run_id", ""))
                return {
                    "status": "completed",
                    "agents": agent_results,
                    "synthesis": synth_result.get("result", ""),
                }
            except Exception as e:
                logger.exception("Synthesizer failed")
                return {
                    "status": "partial",
                    "agents": agent_results,
                    "synthesis_error": str(e),
                }

        has_failures = any(r["status"] == "failed" for r in agent_results)
        return {
            "status": "partial" if has_failures else "completed",
            "agents": agent_results,
        }
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_swarm.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add server/src/warren/swarm.py server/tests/test_swarm.py
git commit -m "feat: add parallel swarm orchestrator"
```

---

## Phase 9: Swarms API Endpoints

### Task 11: Add /api/swarms endpoints

**Files:**
- Modify: `server/src/warren/app.py`
- Modify: `server/tests/test_app.py`

**Step 1: Write failing tests**

```python
@pytest.mark.asyncio
async def test_list_swarms(client):
    resp = await client.get("/api/swarms", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {}


@pytest.mark.asyncio
async def test_run_swarm_not_found(client):
    resp = await client.post("/api/swarms/nonexistent/run", headers=AUTH_HEADERS)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_swarm_run_not_found(client):
    resp = await client.get("/api/swarms/runs/fake-id", headers=AUTH_HEADERS)
    assert resp.status_code == 404
```

**Step 2: Run tests, verify they fail**

**Step 3: Add endpoints to app.py**

```python
from warren.swarm import ParallelSwarm

# -- Swarms API --

@app.get("/api/swarms")
async def list_swarms(
    request: Request,
    _token: str = Depends(require_auth),
):
    config = request.app.state.config
    return {
        name: {
            "type": s.type,
            "agents": [a.name for a in s.agents],
            "notify": s.notify,
        }
        for name, s in config.swarms.items()
    }

@app.post("/api/swarms/{swarm_name}/run")
async def run_swarm(
    swarm_name: str,
    request: Request,
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    config = request.app.state.config
    if swarm_name not in config.swarms:
        raise HTTPException(status_code=404, detail=f"Unknown swarm: {swarm_name}")

    swarm_config = config.swarms[swarm_name]
    nanoclaw: NanoClawClient = request.app.state.nanoclaw

    run = await db.create_swarm_run(swarm_name=swarm_name, status="running")

    async def _run():
        try:
            # Determine repo path from first agent's context
            repo_path = ""
            swarm = ParallelSwarm(
                config=swarm_config,
                nanoclaw=nanoclaw,
                repo_path=repo_path,
            )
            result = await swarm.run()
            await db.complete_swarm_run(
                run["id"],
                status=result.get("status", "completed"),
                result=str(result),
            )
        except Exception as e:
            logger.exception("Swarm run failed: %s", swarm_name)
            await db.complete_swarm_run(run["id"], status="failed", result=str(e))

    asyncio.create_task(_run())
    return {"run_id": run["id"], "swarm_name": swarm_name, "status": "running"}

@app.get("/api/swarms/runs/{run_id}")
async def get_swarm_run(
    run_id: str,
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    run = await db.get_swarm_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Swarm run not found")
    return run
```

**Step 4: Run tests, verify they pass**

**Step 5: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: add /api/swarms endpoints"
```

---

## Phase 10: Monitoring API

### Task 12: Add /api/monitor endpoints

**Files:**
- Modify: `server/src/warren/app.py`
- Modify: `server/tests/test_app.py`

**Step 1: Write failing tests**

```python
@pytest.mark.asyncio
async def test_monitor_health(client):
    resp = await client.get("/api/monitor/health", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert "status" in data


@pytest.mark.asyncio
async def test_monitor_alerts_empty(client):
    resp = await client.get("/api/monitor/alerts", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    assert resp.json() == []
```

**Step 2: Implement endpoints**

```python
import shutil

# -- Monitor API --

@app.get("/api/monitor/health")
async def monitor_health(
    request: Request,
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    runner: ClaudeRunner = request.app.state.runner
    disk = shutil.disk_usage("/")
    return {
        "status": "ok",
        "active_sessions": runner.active_count,
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "disk_total_gb": round(disk.total / (1024**3), 1),
    }

@app.get("/api/monitor/alerts")
async def monitor_alerts(
    limit: int = Query(default=20, ge=1, le=100),
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    return await db.list_alerts(limit=limit)

@app.get("/api/monitor/metrics")
async def monitor_metrics(
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    task_runs = await db.list_task_runs(limit=50)
    return {
        "recent_task_runs": task_runs,
    }
```

**Step 3: Run tests, verify they pass**

**Step 4: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: add /api/monitor endpoints for health, alerts, metrics"
```

---

## Phase 11: Wire Scheduler into App Lifespan

### Task 13: Start scheduler loop alongside lifecycle loop

**Files:**
- Modify: `server/src/warren/app.py`

**Step 1: Update lifespan**

In the `lifespan` function, after the lifecycle_task:

```python
from warren.scheduler import scheduler_loop

# Start scheduler if tasks are configured
scheduler_task = None
if config.scheduled_tasks:
    scheduler_task = asyncio.create_task(scheduler_loop(
        tasks=config.scheduled_tasks,
        repos=config.repos,
        nanoclaw=app.state.nanoclaw,
        db=db,
        interval=30,
    ))

yield

if scheduler_task:
    scheduler_task.cancel()
lifecycle_task.cancel()
```

**Step 2: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All pass

**Step 3: Commit**

```bash
git add server/src/warren/app.py
git commit -m "feat: wire scheduler loop into app lifespan"
```

---

## Phase 12: Container Integration for ClaudeRunner

### Task 14: Add container execution mode to ClaudeRunner

This task depends on NanoClaw API discovery (Task 2). The exact implementation depends on how NanoClaw exposes container execution.

**Files:**
- Modify: `server/src/warren/claude_runner.py`
- Modify: `server/tests/test_app.py`

**Concept:** ClaudeRunner gains a `container_mode` flag. When true, it delegates to NanoClaw's container API instead of spawning a bare subprocess. The NanoClaw client wraps the container lifecycle.

**Step 1: Write failing test**

```python
@pytest.mark.asyncio
async def test_runner_container_mode():
    """ClaudeRunner in container mode delegates to NanoClaw."""
    from unittest.mock import AsyncMock
    from warren.claude_runner import ClaudeRunner

    mock_nanoclaw = AsyncMock()
    mock_nanoclaw.run_agent.return_value = {"run_id": "c1", "status": "running"}

    runner = ClaudeRunner(claude_bin="claude", nanoclaw=mock_nanoclaw)
    # Implementation TBD based on NanoClaw API discovery
```

**Note:** Full implementation details for this task will be refined after Task 2 (NanoClaw API discovery). The interface contract is: ClaudeRunner optionally accepts a NanoClaw client and uses it for container-wrapped execution.

**Step 2: Implement based on discovered API**

**Step 3: Commit**

```bash
git commit -m "feat: add container execution mode to ClaudeRunner via NanoClaw"
```

---

## Phase 13: R1 UI — Task Dashboard

### Task 15: Add task dashboard view to R1 Creation

**Files:**
- Create or modify: `creation/tasks.html` (or add section to existing views)
- Modify: `creation/index.html` (command palette entry)

**Step 1:** Add a new view that calls `GET /api/tasks` and displays:
- Task name, schedule (human-readable), last run status, next run time
- Tap task to see `GET /api/tasks/{name}/history`
- "Run Now" button calls `POST /api/tasks/{name}/trigger`

**Step 2:** Add command palette entry "TASKS" that navigates to this view

**Step 3:** Style within 240x282 constraints — compact list with status indicators

**Step 4: Commit**

```bash
git commit -m "feat: add task dashboard to R1 Creation UI"
```

---

## Phase 14: R1 UI — Swarm View

### Task 16: Add swarm view to R1 Creation

**Files:**
- Create or modify: `creation/swarms.html`
- Modify: `creation/index.html`

**Step 1:** View shows available swarms from `GET /api/swarms`
- "Run" button calls `POST /api/swarms/{name}/run`
- Active swarm shows agent progress (poll `GET /api/swarms/runs/{id}`)
- Final result displayed as formatted text

**Step 2: Commit**

```bash
git commit -m "feat: add swarm view to R1 Creation UI"
```

---

## Phase 15: R1 UI — Monitor View

### Task 17: Add monitor view to R1 Creation

**Files:**
- Create or modify: `creation/monitor.html`
- Modify: `creation/index.html`

**Step 1:** View calls `GET /api/monitor/health` and displays:
- Green/yellow/red status indicator
- Active sessions count
- Disk usage bar
- Recent alerts from `GET /api/monitor/alerts`

**Step 2: Commit**

```bash
git commit -m "feat: add monitor dashboard to R1 Creation UI"
```

---

## Phase 16: Self-Improving Ops (Future)

### Task 18: Meta-agent review cycle

This is the most speculative feature. Implement after phases 1-15 are stable.

**Concept:** A special scheduled task that:
1. Reads task run history from the DB
2. Sends it to a Claude agent with a prompt like "Review these task results. Suggest improvements."
3. Stores the suggestions as alerts with level="suggestion"
4. User reviews suggestions from R1 monitor view or WhatsApp

**Implementation:** This is just a specially-configured scheduled task — no new code needed beyond what phases 6-10 provide. Define it in config:

```yaml
scheduled_tasks:
  meta-review:
    schedule: "0 9 * * 5"  # Friday 9am
    prompt: |
      Review the past week's scheduled task results. Identify patterns,
      recurring issues, and suggest improvements to task schedules or prompts.
    container_profile: readonly
    notify: [r1, whatsapp]
```

---

## Dependency Graph

```
Task 1 (Deploy NanoClaw) ──→ Task 2 (API Discovery)
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
              Task 3 (Client)  Task 4 (Config)  Task 5 (Settings)
                    │               │               │
                    └───────────────┼───────────────┘
                                    ▼
                              Task 6 (DB Schema)
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
             Task 7-8          Task 10-11      Task 12
            (Scheduler)         (Swarms)      (Monitor API)
                    │               │               │
                    ▼               ▼               ▼
              Task 9           Task 11         Task 13
            (Tasks API)     (Swarms API)    (Wire scheduler)
                    │               │               │
                    └───────────────┼───────────────┘
                                    ▼
                              Task 14
                          (Container Runner)
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
              Task 15          Task 16         Task 17
            (R1 Tasks UI)   (R1 Swarms UI)  (R1 Monitor UI)
                                    │
                                    ▼
                              Task 18
                          (Self-improving)
```

## Notes

- **httpx** is already available (used by test client). Verify it's in prod dependencies for the NanoClaw client.
- **croniter** needs to be added as a dependency (Task 7).
- Tasks 1-2 are manual VPS work. All code tasks (3+) assume API discovery is complete.
- Container profile details may change based on NanoClaw's actual container API.
- The NanoClaw client (`nanoclaw.py`) is intentionally thin — it wraps HTTP calls. If NanoClaw provides a Python SDK, use that instead.
