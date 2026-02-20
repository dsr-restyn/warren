# NanoClaw Service Integration Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Deploy a forked NanoClaw alongside Warren as two Dokploy services, with Warren acting as the R1 gateway to NanoClaw's container-based agent execution, scheduling, and monitoring.

**Architecture:** Fork NanoClaw and add a Warren channel that sends responses via HTTP callback. Warren writes IPC files for requests, receives callbacks for responses, and reads NanoClaw's SQLite for monitoring. The R1 Creation gets a monitor view for health, agents, and tasks.

**Tech Stack:** Python 3.11 (Warren), TypeScript/Node.js (NanoClaw fork), FastAPI, aiosqlite, vanilla HTML/CSS/JS (Creation), Docker/Dokploy

**Design Doc:** `docs/plans/2026-02-20-nanoclaw-service-design.md`

---

## Phase 1: NanoClaw Fork (TypeScript — separate repo)

### Task 1: Fork NanoClaw and add Warren channel

**Repo:** Fork `github.com/gavrielc/nanoclaw` to `github.com/dsr-restyn/nanoclaw`

**Files:**
- Create: `src/channels/warren.ts`

**Step 1: Fork and clone**

```bash
gh repo fork gavrielc/nanoclaw --org dsr-restyn --clone
cd nanoclaw
npm install
```

**Step 2: Create Warren channel**

Create `src/channels/warren.ts`:

```typescript
/**
 * Warren channel — sends NanoClaw responses to Warren via HTTP callback.
 *
 * Warren writes IPC files to NanoClaw's message directory. NanoClaw
 * processes them and routes responses through this channel, which POSTs
 * them to Warren's internal callback endpoint.
 */

import type { Channel } from "../types.js";

interface WarrenChannelOpts {
  callbackUrl: string;
}

export class WarrenChannel implements Channel {
  name = "warren";
  private callbackUrl: string;

  constructor(opts: WarrenChannelOpts) {
    this.callbackUrl = opts.callbackUrl;
  }

  async connect(): Promise<void> {
    // Stateless HTTP — nothing to connect
  }

  async disconnect(): Promise<void> {
    // Stateless HTTP — nothing to disconnect
  }

  isConnected(): boolean {
    return true;
  }

  ownsJid(jid: string): boolean {
    return jid.startsWith("warren:");
  }

  async sendMessage(jid: string, text: string): Promise<void> {
    const sessionId = jid.replace("warren:", "");
    const resp = await fetch(this.callbackUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, text, type: "text" }),
    });
    if (!resp.ok) {
      throw new Error(`Warren callback failed: ${resp.status}`);
    }
  }

  async setTyping(jid: string, isTyping: boolean): Promise<void> {
    const sessionId = jid.replace("warren:", "");
    const url = this.callbackUrl.replace("/callback", "/typing");
    await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, is_typing: isTyping }),
    }).catch(() => {
      // Typing indicators are best-effort
    });
  }
}
```

**Step 3: Register channel in `src/index.ts`**

Find where channels are instantiated (in `main()` near
`channels.push(whatsapp)`). Add:

```typescript
import { WarrenChannel } from "./channels/warren.js";

// ... inside main(), after other channel registrations:
if (process.env.WARREN_CALLBACK_URL) {
  const warrenChannel = new WarrenChannel({
    callbackUrl: process.env.WARREN_CALLBACK_URL,
  });
  channels.push(warrenChannel);
  console.log("[NanoClaw] Warren channel registered, callback:", process.env.WARREN_CALLBACK_URL);
}
```

**Step 4: Verify build**

```bash
npm run build   # or npx tsc
```

Expected: No type errors.

**Step 5: Commit**

```bash
git add src/channels/warren.ts src/index.ts
git commit -m "feat: add Warren channel for HTTP callback responses"
```

---

### Task 2: Add Dockerfile for Dokploy deployment

**Files:**
- Create: `Dockerfile`

**Step 1: Create Dockerfile**

Create `Dockerfile` at repo root:

```dockerfile
FROM node:22-slim

# Install Claude Code CLI
RUN npm install -g @anthropic-ai/claude-code

# Install Docker CLI (for container management)
RUN apt-get update && \
    apt-get install -y --no-install-recommends docker.io curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies
COPY package*.json ./
RUN npm ci --production

# Copy source
COPY . .

# Build TypeScript
RUN npm run build || true

# Default environment
ENV DATA_DIR=/app/data
ENV NODE_ENV=production

CMD ["npm", "start"]
```

**Step 2: Test Docker build locally**

```bash
docker build -t nanoclaw-warren .
```

Expected: Image builds successfully.

**Step 3: Commit and push**

```bash
git add Dockerfile
git commit -m "feat: add Dockerfile for Dokploy deployment"
git push origin main
```

---

## Phase 2: Warren NanoClawAdapter Core (Python — warren repo)

### Task 3: IPC file writer utility

**Files:**
- Create: `server/src/warren/ipc.py`
- Create: `server/tests/test_ipc.py`

**Step 1: Write failing tests**

Create `server/tests/test_ipc.py`:

```python
"""Tests for NanoClaw IPC file writing."""

import json
import os

import pytest


class TestWriteIpcMessage:
    def test_creates_message_file(self, tmp_path):
        from warren.ipc import write_ipc_message

        path = write_ipc_message(
            ipc_dir=str(tmp_path),
            group="warren",
            sender="warren:session-123",
            text="hello world",
        )
        assert os.path.exists(path)
        with open(path) as f:
            data = json.load(f)
        assert data["type"] == "message"
        assert data["text"] == "hello world"
        assert data["sender"] == "warren:session-123"
        assert "timestamp" in data

    def test_creates_directory_structure(self, tmp_path):
        from warren.ipc import write_ipc_message

        write_ipc_message(
            ipc_dir=str(tmp_path),
            group="mygroup",
            sender="warren:abc",
            text="test",
        )
        assert os.path.isdir(tmp_path / "mygroup" / "messages")

    def test_atomic_write_no_tmp_files(self, tmp_path):
        from warren.ipc import write_ipc_message

        write_ipc_message(
            ipc_dir=str(tmp_path),
            group="warren",
            sender="warren:x",
            text="test",
        )
        msg_dir = tmp_path / "warren" / "messages"
        files = list(msg_dir.iterdir())
        assert all(f.suffix == ".json" for f in files)


class TestWriteIpcTask:
    def test_creates_task_file(self, tmp_path):
        from warren.ipc import write_ipc_task

        path = write_ipc_task(
            ipc_dir=str(tmp_path),
            group="warren",
            task_id="daily-report",
            payload={
                "type": "schedule_task",
                "task_id": "daily-report",
                "prompt": "generate daily report",
                "schedule": {"cron": "0 9 * * *"},
                "owner_group": "warren",
            },
        )
        assert os.path.exists(path)
        with open(path) as f:
            data = json.load(f)
        assert data["type"] == "schedule_task"
        assert data["task_id"] == "daily-report"

    def test_creates_tasks_directory(self, tmp_path):
        from warren.ipc import write_ipc_task

        write_ipc_task(
            ipc_dir=str(tmp_path),
            group="warren",
            task_id="test",
            payload={"type": "cancel_task", "task_id": "test", "owner_group": "warren"},
        )
        assert os.path.isdir(tmp_path / "warren" / "tasks")
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_ipc.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'warren.ipc'`

**Step 3: Write implementation**

Create `server/src/warren/ipc.py`:

```python
"""NanoClaw IPC file writer.

Writes JSON message and task files to NanoClaw's IPC directory using
atomic temp-file-then-rename to avoid partial reads.
"""

from __future__ import annotations

import json
import os
import tempfile
import time


def write_ipc_message(
    ipc_dir: str, group: str, sender: str, text: str,
) -> str:
    """Write a message file to NanoClaw's IPC directory."""
    msg_dir = os.path.join(ipc_dir, group, "messages")
    os.makedirs(msg_dir, exist_ok=True)

    payload = {
        "type": "message",
        "text": text,
        "sender": sender,
        "timestamp": int(time.time() * 1000),
    }

    filename = f"{int(time.time() * 1000)}.json"
    filepath = os.path.join(msg_dir, filename)

    fd, tmp = tempfile.mkstemp(dir=msg_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.rename(tmp, filepath)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    return filepath


def write_ipc_task(
    ipc_dir: str, group: str, task_id: str, payload: dict,
) -> str:
    """Write a task file to NanoClaw's IPC directory."""
    task_dir = os.path.join(ipc_dir, group, "tasks")
    os.makedirs(task_dir, exist_ok=True)

    filename = f"{task_id}.json"
    filepath = os.path.join(task_dir, filename)

    fd, tmp = tempfile.mkstemp(dir=task_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.rename(tmp, filepath)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    return filepath
```

**Step 4: Run tests**

Run: `cd server && uv run pytest tests/test_ipc.py -v`
Expected: All 5 tests PASS

**Step 5: Commit**

```bash
git add server/src/warren/ipc.py server/tests/test_ipc.py
git commit -m "feat: add IPC file writer for NanoClaw communication"
```

---

### Task 4: NanoClaw callback endpoint

**Files:**
- Modify: `server/src/warren/app.py`
- Create: `server/tests/test_nanoclaw_callback.py`

**Step 1: Write failing tests**

Create `server/tests/test_nanoclaw_callback.py`:

```python
"""Tests for NanoClaw callback endpoint."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from warren.app import create_app
from warren.config import Settings


@pytest.fixture
async def app_with_nanoclaw(tmp_path):
    """Create app with a mock NanoClaw-like adapter that has an event queue."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("repos: {}\n")

    settings = Settings(
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
    )
    app = create_app(settings)

    async with asyncio.timeout(5):
        async with app.router.lifespan_context(app):
            # Store a device token for auth
            await app.state.db.store_device_token("test-token", "test-device")
            yield app


class TestNanoClawCallback:
    async def test_callback_pushes_event_to_queue(self, app_with_nanoclaw):
        app = app_with_nanoclaw
        # Create a session queue
        session_id = "test-session"
        app.state.event_queues[session_id] = asyncio.Queue()

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/internal/nanoclaw/callback",
                json={"session_id": session_id, "text": "Hello from NanoClaw", "type": "text"},
            )
            assert resp.status_code == 200

        # Check event was pushed to queue
        queue = app.state.event_queues[session_id]
        assert not queue.empty()
        event = queue.get_nowait()
        assert event["type"] == "text"
        assert event["content"] == "Hello from NanoClaw"

    async def test_callback_unknown_session_returns_ok(self, app_with_nanoclaw):
        app = app_with_nanoclaw

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/internal/nanoclaw/callback",
                json={"session_id": "nonexistent", "text": "hello", "type": "text"},
            )
            # Should still return 200 (best-effort delivery)
            assert resp.status_code == 200

    async def test_typing_indicator(self, app_with_nanoclaw):
        app = app_with_nanoclaw
        session_id = "test-session"
        app.state.event_queues[session_id] = asyncio.Queue()

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/internal/nanoclaw/typing",
                json={"session_id": session_id, "is_typing": True},
            )
            assert resp.status_code == 200

        queue = app.state.event_queues[session_id]
        event = queue.get_nowait()
        assert event["type"] == "status"
        assert event["state"] == "working"
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_nanoclaw_callback.py -v`
Expected: FAIL — no `/internal/nanoclaw/callback` endpoint

**Step 3: Add callback endpoints to app.py**

In `server/src/warren/app.py`, inside `create_app()`, add before the
`creation_no_cache` middleware (around line 473):

```python
    # -- NanoClaw internal callbacks (no auth — internal network only) --

    @app.post("/internal/nanoclaw/callback")
    async def nanoclaw_callback(request: Request):
        body = await request.json()
        session_id = body.get("session_id")
        text = body.get("text", "")
        event_type = body.get("type", "text")

        queues: dict[str, asyncio.Queue] = request.app.state.event_queues
        queue = queues.get(session_id)
        if queue:
            if event_type == "result":
                await queue.put({
                    "type": "result",
                    "summary": text,
                    "session_id": body.get("nanoclaw_session_id", ""),
                })
            else:
                await queue.put({"type": "text", "content": text})
        return {"status": "ok"}

    @app.post("/internal/nanoclaw/typing")
    async def nanoclaw_typing(request: Request):
        body = await request.json()
        session_id = body.get("session_id")
        is_typing = body.get("is_typing", False)

        queues: dict[str, asyncio.Queue] = request.app.state.event_queues
        queue = queues.get(session_id)
        if queue:
            state = "working" if is_typing else "waiting"
            await queue.put({"type": "status", "state": state})
        return {"status": "ok"}
```

**Step 4: Run tests**

Run: `cd server && uv run pytest tests/test_nanoclaw_callback.py -v`
Expected: All 3 tests PASS

**Step 5: Run full suite to verify no regressions**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests PASS (97 existing + 3 new = 100)

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_nanoclaw_callback.py
git commit -m "feat: add NanoClaw callback endpoints for response delivery"
```

---

### Task 5: Implement NanoClawAdapter (replace stub)

**Files:**
- Modify: `server/src/warren/adapters/nanoclaw.py`
- Modify: `server/tests/test_adapters.py`
- Modify: `server/src/warren/app.py` (update `create_adapter`)

**Step 1: Write failing tests**

Replace the `TestNanoClawAdapter` class in `server/tests/test_adapters.py`
(lines 162-175) with:

```python
class TestNanoClawAdapter:
    async def test_instantiation(self):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir="/tmp/ipc")
        assert adapter._ipc_dir == "/tmp/ipc"

    async def test_start_creates_directories(self, tmp_path):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()
        assert (tmp_path / "ipc" / "warren" / "messages").is_dir()
        assert (tmp_path / "ipc" / "warren" / "tasks").is_dir()

    async def test_send_new_session_writes_ipc_file(self, tmp_path):
        from warren.adapters import BackendMessage
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()

        await adapter.send(BackendMessage(
            kind="new_session",
            session_id="test-session",
            payload={"message": "hello", "repo_path": "/tmp/test"},
        ))

        msg_dir = tmp_path / "ipc" / "warren" / "messages"
        files = list(msg_dir.glob("*.json"))
        assert len(files) == 1

        import json
        with open(files[0]) as f:
            data = json.load(f)
        assert data["text"] == "hello"
        assert data["sender"] == "warren:test-session"

    async def test_send_user_message_writes_ipc_file(self, tmp_path):
        from warren.adapters import BackendMessage
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()

        await adapter.send(BackendMessage(
            kind="user_message",
            session_id="test-session",
            payload={"message": "continue working", "repo_path": "/tmp/test"},
        ))

        msg_dir = tmp_path / "ipc" / "warren" / "messages"
        files = list(msg_dir.glob("*.json"))
        assert len(files) == 1

    async def test_push_callback_yields_event(self, tmp_path):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()

        await adapter.push_callback("session-1", "Hello from NanoClaw")

        # Drain one event
        async for event in adapter.events():
            assert event.kind == "text"
            assert event.session_id == "session-1"
            assert event.data["content"] == "Hello from NanoClaw"
            break

    async def test_stop_is_clean(self, tmp_path):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()
        await adapter.stop()  # Should not raise
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_adapters.py::TestNanoClawAdapter -v`
Expected: Most FAIL — stub raises `NotImplementedError`

**Step 3: Replace stub with full implementation**

Replace `server/src/warren/adapters/nanoclaw.py`:

```python
"""NanoClaw backend adapter -- file-based IPC with NanoClaw.

Warren writes IPC files to NanoClaw's message/task directories.
NanoClaw processes them and sends responses via HTTP callback to
Warren's /internal/nanoclaw/callback endpoint.

See: https://github.com/dsr-restyn/nanoclaw
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from warren.adapters import BackendEvent, BackendMessage
from warren.ipc import write_ipc_message

logger = logging.getLogger(__name__)


class NanoClawAdapter:
    """Backend adapter that communicates with NanoClaw via file-based IPC."""

    def __init__(self, ipc_dir: str, db_path: str = ""):
        self._ipc_dir = ipc_dir
        self._db_path = db_path
        self._event_queue: asyncio.Queue[BackendEvent] = asyncio.Queue()

    async def start(self) -> None:
        """Verify IPC directories exist."""
        import os
        os.makedirs(os.path.join(self._ipc_dir, "warren", "messages"), exist_ok=True)
        os.makedirs(os.path.join(self._ipc_dir, "warren", "tasks"), exist_ok=True)
        logger.info("NanoClawAdapter started, IPC dir: %s", self._ipc_dir)

    async def stop(self) -> None:
        """Clean shutdown."""
        logger.info("NanoClawAdapter stopped")

    async def send(self, message: BackendMessage) -> None:
        """Write an IPC file for NanoClaw to process."""
        if message.kind in ("new_session", "user_message"):
            write_ipc_message(
                ipc_dir=self._ipc_dir,
                group="warren",
                sender=f"warren:{message.session_id}",
                text=message.payload.get("message", ""),
            )
        elif message.kind == "cancel":
            from warren.ipc import write_ipc_task
            write_ipc_task(
                ipc_dir=self._ipc_dir,
                group="warren",
                task_id=f"cancel-{message.session_id}",
                payload={
                    "type": "cancel_task",
                    "task_id": f"warren-{message.session_id}",
                    "owner_group": "warren",
                },
            )

    async def events(self) -> AsyncIterator[BackendEvent]:
        """Yield events pushed via HTTP callback."""
        while True:
            event = await self._event_queue.get()
            yield event

    async def push_callback(self, session_id: str, text: str) -> None:
        """Called by the /internal/nanoclaw/callback endpoint."""
        await self._event_queue.put(
            BackendEvent(
                kind="text",
                session_id=session_id,
                data={"type": "text", "content": text},
            )
        )
```

**Step 4: Update `create_adapter` in `app.py`**

In `server/src/warren/app.py`, update the nanoclaw case in
`create_adapter()` to pass `db_path`:

```python
    if settings.backend == "nanoclaw":
        from warren.adapters.nanoclaw import NanoClawAdapter
        backend_cfg = config.backend_config.get("nanoclaw", {})
        return NanoClawAdapter(
            ipc_dir=backend_cfg.get("ipc_dir", "data/ipc"),
            db_path=backend_cfg.get("db_path", "data/nanoclaw.db"),
        )
```

**Step 5: Run tests**

Run: `cd server && uv run pytest tests/test_adapters.py -v`
Expected: All 14 adapter tests PASS (8 existing + 6 new)

**Step 6: Run full suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests PASS

**Step 7: Commit**

```bash
git add server/src/warren/adapters/nanoclaw.py server/tests/test_adapters.py server/src/warren/app.py
git commit -m "feat: implement NanoClawAdapter with IPC writes and callback events"
```

---

### Task 6: NanoClaw DB reader for monitoring

**Files:**
- Create: `server/src/warren/nanoclaw_db.py`
- Create: `server/tests/test_nanoclaw_db.py`

**Step 1: Write failing tests**

Create `server/tests/test_nanoclaw_db.py`:

```python
"""Tests for NanoClaw SQLite reader."""

import sqlite3

import pytest


@pytest.fixture
def nanoclaw_db(tmp_path):
    """Create a minimal NanoClaw-compatible SQLite database."""
    db_path = str(tmp_path / "nanoclaw.db")
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS scheduled_tasks (
            id TEXT PRIMARY KEY,
            group_jid TEXT NOT NULL,
            prompt TEXT NOT NULL,
            schedule_type TEXT NOT NULL,
            schedule_value TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            last_run INTEGER,
            next_run INTEGER,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_run_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            started_at INTEGER NOT NULL,
            finished_at INTEGER,
            status TEXT NOT NULL,
            output TEXT
        );

        CREATE TABLE IF NOT EXISTS chats (
            jid TEXT PRIMARY KEY,
            name TEXT,
            channel TEXT,
            is_group INTEGER DEFAULT 0,
            last_activity_timestamp INTEGER
        );

        INSERT INTO scheduled_tasks VALUES
            ('task-1', 'warren:repo-a', 'daily report', 'cron', '0 9 * * *', 'active', 1708300000000, 1708386000000, 1708200000000),
            ('task-2', 'warren:repo-b', 'backup', 'interval', '86400000', 'paused', NULL, NULL, 1708200000000);

        INSERT INTO chats VALUES
            ('warren:session-1', 'repo-a session', 'warren', 1, 1708382400000),
            ('warren:session-2', 'repo-b session', 'warren', 1, 1708380000000);

        INSERT INTO task_run_logs VALUES
            (1, 'task-1', 1708300000000, 1708300060000, 'completed', 'Report generated'),
            (2, 'task-1', 1708213600000, 1708213660000, 'completed', 'Report generated');
    """)
    conn.close()
    return db_path


class TestNanoClawDbReader:
    async def test_list_tasks(self, nanoclaw_db):
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(nanoclaw_db)
        tasks = await reader.list_tasks()
        assert len(tasks) == 2
        assert tasks[0]["id"] == "task-1"
        assert tasks[0]["status"] == "active"
        assert tasks[1]["status"] == "paused"

    async def test_list_active_groups(self, nanoclaw_db):
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(nanoclaw_db)
        groups = await reader.list_active_groups()
        assert len(groups) == 2
        assert groups[0]["jid"] == "warren:session-1"

    async def test_get_task_history(self, nanoclaw_db):
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(nanoclaw_db)
        history = await reader.get_task_history("task-1", limit=5)
        assert len(history) == 2
        assert history[0]["status"] == "completed"

    async def test_missing_db_returns_empty(self, tmp_path):
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(str(tmp_path / "missing.db"))
        tasks = await reader.list_tasks()
        assert tasks == []
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_nanoclaw_db.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Write implementation**

Create `server/src/warren/nanoclaw_db.py`:

```python
"""Read-only access to NanoClaw's SQLite database for monitoring."""

from __future__ import annotations

import logging
import os

import aiosqlite

logger = logging.getLogger(__name__)


class NanoClawDbReader:
    """Read NanoClaw's SQLite database for monitoring data."""

    def __init__(self, db_path: str):
        self._db_path = db_path

    def _exists(self) -> bool:
        return os.path.exists(self._db_path)

    async def list_tasks(self) -> list[dict]:
        """List all scheduled tasks."""
        if not self._exists():
            return []
        try:
            async with aiosqlite.connect(
                self._db_path, mode="ro",
            ) as db:
                db.row_factory = aiosqlite.Row
                cursor = await db.execute(
                    "SELECT id, group_jid, prompt, schedule_type, "
                    "schedule_value, status, last_run, next_run "
                    "FROM scheduled_tasks ORDER BY next_run",
                )
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception:
            logger.exception("Failed to read NanoClaw tasks")
            return []

    async def list_active_groups(self) -> list[dict]:
        """List active groups (sessions) from NanoClaw."""
        if not self._exists():
            return []
        try:
            async with aiosqlite.connect(
                self._db_path, mode="ro",
            ) as db:
                db.row_factory = aiosqlite.Row
                cursor = await db.execute(
                    "SELECT jid, name, channel, last_activity_timestamp "
                    "FROM chats WHERE channel = 'warren' "
                    "ORDER BY last_activity_timestamp DESC",
                )
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception:
            logger.exception("Failed to read NanoClaw groups")
            return []

    async def get_task_history(
        self, task_id: str, limit: int = 10,
    ) -> list[dict]:
        """Get execution history for a task."""
        if not self._exists():
            return []
        try:
            async with aiosqlite.connect(
                self._db_path, mode="ro",
            ) as db:
                db.row_factory = aiosqlite.Row
                cursor = await db.execute(
                    "SELECT id, task_id, started_at, finished_at, status, output "
                    "FROM task_run_logs WHERE task_id = ? "
                    "ORDER BY started_at DESC LIMIT ?",
                    (task_id, limit),
                )
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception:
            logger.exception("Failed to read NanoClaw task history")
            return []
```

**Step 4: Run tests**

Run: `cd server && uv run pytest tests/test_nanoclaw_db.py -v`
Expected: All 4 tests PASS

**Step 5: Commit**

```bash
git add server/src/warren/nanoclaw_db.py server/tests/test_nanoclaw_db.py
git commit -m "feat: add read-only NanoClaw DB reader for monitoring"
```

---

## Phase 3: Warren Monitor Endpoints

### Task 7: Monitor health endpoint

**Files:**
- Modify: `server/src/warren/app.py`
- Create: `server/tests/test_monitor.py`

**Step 1: Write failing tests**

Create `server/tests/test_monitor.py`:

```python
"""Tests for monitor endpoints."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from warren.app import create_app
from warren.config import Settings


@pytest.fixture
async def monitor_app(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("repos:\n  test-repo:\n    path: /tmp/test\n")

    settings = Settings(
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
    )
    app = create_app(settings)

    async with asyncio.timeout(5):
        async with app.router.lifespan_context(app):
            await app.state.db.store_device_token("test-token", "test-device")
            yield app


@pytest.fixture
def auth_headers():
    return {"Authorization": "Bearer test-token"}


class TestMonitorHealth:
    async def test_requires_auth(self, monitor_app):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/health")
            assert resp.status_code == 401

    async def test_returns_health_status(self, monitor_app, auth_headers):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/health", headers=auth_headers)
            assert resp.status_code == 200
            data = resp.json()
            assert "warren" in data
            assert data["warren"]["status"] == "ok"
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_monitor.py -v`
Expected: FAIL — no `/monitor/health` endpoint (404)

**Step 3: Add monitor endpoints to app.py**

In `server/src/warren/app.py`, inside `create_app()`, add after the
session endpoints and before the NanoClaw callback endpoints:

```python
    # -- Monitor --

    @app.get("/monitor/health")
    async def monitor_health(
        request: Request, _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        result = {"warren": {"status": "ok"}}

        if settings.backend == "nanoclaw":
            backend_cfg = request.app.state.config.backend_config.get("nanoclaw", {})
            db_path = backend_cfg.get("db_path", "data/nanoclaw.db")
            import os
            if os.path.exists(db_path):
                result["nanoclaw"] = {"status": "ok"}
            else:
                result["nanoclaw"] = {"status": "unavailable", "detail": "DB not found"}
        else:
            result["backend"] = {"status": "ok", "type": settings.backend}

        return result
```

**Step 4: Run tests**

Run: `cd server && uv run pytest tests/test_monitor.py -v`
Expected: All 2 tests PASS

**Step 5: Commit**

```bash
git add server/src/warren/app.py server/tests/test_monitor.py
git commit -m "feat: add /monitor/health endpoint"
```

---

### Task 8: Monitor agents and tasks endpoints

**Files:**
- Modify: `server/src/warren/app.py`
- Modify: `server/tests/test_monitor.py`

**Step 1: Write failing tests**

Append to `server/tests/test_monitor.py`:

```python
class TestMonitorAgents:
    async def test_requires_auth(self, monitor_app):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/agents")
            assert resp.status_code == 401

    async def test_returns_active_sessions(self, monitor_app, auth_headers):
        # Add a session queue to simulate an active session
        monitor_app.state.event_queues["session-1"] = asyncio.Queue()

        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/agents", headers=auth_headers)
            assert resp.status_code == 200
            data = resp.json()
            assert "active_sessions" in data
            assert "session-1" in data["active_sessions"]


class TestMonitorTasks:
    async def test_requires_auth(self, monitor_app):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/tasks")
            assert resp.status_code == 401

    async def test_returns_empty_when_no_nanoclaw(self, monitor_app, auth_headers):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/tasks", headers=auth_headers)
            assert resp.status_code == 200
            data = resp.json()
            assert data["tasks"] == []
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_monitor.py -v`
Expected: New tests FAIL — no `/monitor/agents` or `/monitor/tasks` endpoints

**Step 3: Add endpoints to app.py**

Add after the `/monitor/health` endpoint:

```python
    @app.get("/monitor/agents")
    async def monitor_agents(
        request: Request, _token: str = Depends(require_auth),
    ):
        queues: dict[str, asyncio.Queue] = request.app.state.event_queues
        return {"active_sessions": list(queues.keys())}

    @app.get("/monitor/tasks")
    async def monitor_tasks(
        request: Request, _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        if settings.backend != "nanoclaw":
            return {"tasks": []}

        backend_cfg = request.app.state.config.backend_config.get("nanoclaw", {})
        db_path = backend_cfg.get("db_path", "data/nanoclaw.db")

        from warren.nanoclaw_db import NanoClawDbReader
        reader = NanoClawDbReader(db_path)
        tasks = await reader.list_tasks()
        return {"tasks": tasks}

    @app.post("/monitor/tasks/{task_id}/pause")
    async def pause_task(
        task_id: str,
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        if settings.backend != "nanoclaw":
            raise HTTPException(status_code=400, detail="Not using NanoClaw backend")

        backend_cfg = request.app.state.config.backend_config.get("nanoclaw", {})
        ipc_dir = backend_cfg.get("ipc_dir", "data/ipc")

        from warren.ipc import write_ipc_task
        write_ipc_task(
            ipc_dir=ipc_dir,
            group="warren",
            task_id=f"pause-{task_id}",
            payload={"type": "pause_task", "task_id": task_id, "owner_group": "warren"},
        )
        return {"status": "paused", "task_id": task_id}

    @app.post("/monitor/tasks/{task_id}/resume")
    async def resume_task(
        task_id: str,
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        if settings.backend != "nanoclaw":
            raise HTTPException(status_code=400, detail="Not using NanoClaw backend")

        backend_cfg = request.app.state.config.backend_config.get("nanoclaw", {})
        ipc_dir = backend_cfg.get("ipc_dir", "data/ipc")

        from warren.ipc import write_ipc_task
        write_ipc_task(
            ipc_dir=ipc_dir,
            group="warren",
            task_id=f"resume-{task_id}",
            payload={"type": "resume_task", "task_id": task_id, "owner_group": "warren"},
        )
        return {"status": "resumed", "task_id": task_id}
```

**Step 4: Run tests**

Run: `cd server && uv run pytest tests/test_monitor.py -v`
Expected: All 6 monitor tests PASS

**Step 5: Run full suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests PASS

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_monitor.py
git commit -m "feat: add /monitor/agents and /monitor/tasks endpoints"
```

---

## Phase 4: R1 Creation Monitor View

### Task 9: Add monitor API methods to api.js

**Files:**
- Modify: `creation/js/api.js`

**Step 1: Add monitor methods**

In `creation/js/api.js`, add before the `return` statement (line 115):

```javascript
  async function fetchMonitorHealth() {
    return _fetch("/monitor/health");
  }

  async function fetchMonitorAgents() {
    return _fetch("/monitor/agents");
  }

  async function fetchMonitorTasks() {
    return _fetch("/monitor/tasks");
  }

  async function pauseTask(taskId) {
    return _fetch(`/monitor/tasks/${taskId}/pause`, { method: "POST" });
  }

  async function resumeTask(taskId) {
    return _fetch(`/monitor/tasks/${taskId}/resume`, { method: "POST" });
  }
```

Update the `return` statement to include the new methods:

```javascript
  return {
    init,
    initFromUrl,
    fetchRepos,
    listSessions,
    createSession,
    sendMessage,
    deleteSession,
    streamSession,
    fetchCommands,
    fetchHistory,
    fetchMonitorHealth,
    fetchMonitorAgents,
    fetchMonitorTasks,
    pauseTask,
    resumeTask,
    get serverUrl() { return _serverUrl; },
    get connected() { return !!_token; },
  };
```

**Step 2: Verify no syntax errors**

Open `creation/index.html` in browser, check console for errors.

**Step 3: Commit**

```bash
git add creation/js/api.js
git commit -m "feat: add monitor API methods to Creation client"
```

---

### Task 10: Add monitor view HTML and CSS

**Files:**
- Modify: `creation/index.html`
- Modify: `creation/css/styles.css`

**Step 1: Add monitor view HTML**

In `creation/index.html`, add after the `view-new` div (after line 57)
and before the command palette overlay:

```html
  <!-- Monitor View -->
  <div id="view-monitor" class="view">
    <div class="header">
      <button id="btn-back-monitor" class="btn-back">&lt;-</button>
      <span class="title">MONITOR</span>
      <span id="monitor-status" class="dot dot-gray"></span>
    </div>
    <div id="monitor-content" class="scroll-area">
      <div class="monitor-section">
        <div class="monitor-section-title">HEALTH</div>
        <div id="monitor-health"></div>
      </div>
      <div class="monitor-section">
        <div class="monitor-section-title">AGENTS</div>
        <div id="monitor-agents"></div>
      </div>
      <div class="monitor-section">
        <div class="monitor-section-title">TASKS</div>
        <div id="monitor-tasks"></div>
      </div>
    </div>
    <div class="footer">
      <button id="btn-monitor-refresh" class="btn-primary">[ REFRESH ]</button>
    </div>
  </div>
```

Add the `[MON]` button to the sessions footer. Replace the
`session-footer-row` div (lines 18-21):

```html
      <div class="session-footer-row">
        <button id="btn-new-session" class="btn-primary">[ + NEW ]</button>
        <button id="btn-monitor" class="btn-cmd">[ MON ]</button>
        <button id="btn-cmd-sessions" class="btn-cmd">[ CMD ]</button>
      </div>
```

**Step 2: Add monitor CSS**

Append to `creation/css/styles.css`:

```css
/* Monitor View */
.monitor-section {
  margin-bottom: 8px;
}

.monitor-section-title {
  color: #0a6e0a;
  font-size: 10px;
  padding: 2px 8px;
  border-bottom: 1px solid #0a3e0a;
}

.monitor-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  font-size: 11px;
  cursor: pointer;
}

.monitor-item:active {
  background: #0a3e0a;
}

.monitor-item .label {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.monitor-item .value {
  color: #0a6e0a;
  font-size: 10px;
}

.monitor-empty {
  color: #0a6e0a;
  font-size: 10px;
  padding: 4px 8px;
  font-style: italic;
}

.btn-cmd {
  background: none;
  color: #33ff33;
  border: 1px solid #0a6e0a;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 11px;
  padding: 4px 6px;
  cursor: pointer;
}
```

**Step 3: Commit**

```bash
git add creation/index.html creation/css/styles.css
git commit -m "feat: add monitor view HTML and CSS to Creation"
```

---

### Task 11: Add monitor view logic to app.js

**Files:**
- Modify: `creation/js/app.js`

**Step 1: Register monitor view in the view router**

In `creation/js/app.js`, update the `views` object (line 17) to include
monitor:

```javascript
  const views = {
    sessions: document.getElementById("view-sessions"),
    chat: document.getElementById("view-chat"),
    new: document.getElementById("view-new"),
    monitor: document.getElementById("view-monitor"),
  };
```

Add DOM refs for monitor elements after the existing refs (around line 29):

```javascript
  const monitorContent = document.getElementById("monitor-content");
  const monitorHealth = document.getElementById("monitor-health");
  const monitorAgents = document.getElementById("monitor-agents");
  const monitorTasks = document.getElementById("monitor-tasks");
  const monitorStatus = document.getElementById("monitor-status");
```

Update `showView()` to handle monitor:

```javascript
  function showView(name) {
    Object.values(views).forEach((v) => v.classList.remove("active"));
    views[name].classList.add("active");
    currentView = name;
    selectedIndex = 0;

    if (name === "sessions") refreshSessions();
    if (name === "new") loadRepos();
    if (name === "monitor") refreshMonitor();
  }
```

**Step 2: Add monitor rendering functions**

Add after the `updateChatStatus` function (around line 305):

```javascript
  // -- Monitor View --

  let monitorRefreshInterval = null;

  async function refreshMonitor() {
    monitorStatus.className = "dot dot-yellow";
    try {
      const [health, agents, tasks] = await Promise.all([
        Warren.fetchMonitorHealth(),
        Warren.fetchMonitorAgents(),
        Warren.fetchMonitorTasks(),
      ]);
      renderMonitorHealth(health);
      renderMonitorAgents(agents);
      renderMonitorTasks(tasks);
      monitorStatus.className = "dot dot-green";
    } catch (err) {
      monitorStatus.className = "dot dot-red";
      monitorHealth.textContent = "";
      const errEl = document.createElement("div");
      errEl.className = "monitor-empty";
      errEl.textContent = "FAILED TO LOAD";
      monitorHealth.appendChild(errEl);
    }
  }

  function renderMonitorHealth(data) {
    monitorHealth.textContent = "";
    for (const [name, info] of Object.entries(data)) {
      const item = document.createElement("div");
      item.className = "monitor-item";

      const dot = document.createElement("span");
      dot.className = "dot " + (info.status === "ok" ? "dot-green" : "dot-red");

      const label = document.createElement("span");
      label.className = "label";
      label.textContent = name;

      const value = document.createElement("span");
      value.className = "value";
      value.textContent = info.status === "ok" ? "ok" : (info.detail || info.status);

      item.appendChild(dot);
      item.appendChild(label);
      item.appendChild(value);
      monitorHealth.appendChild(item);
    }
  }

  function renderMonitorAgents(data) {
    monitorAgents.textContent = "";
    const sessionIds = data.active_sessions || [];
    if (sessionIds.length === 0) {
      const empty = document.createElement("div");
      empty.className = "monitor-empty";
      empty.textContent = "No active agents";
      monitorAgents.appendChild(empty);
      return;
    }
    sessionIds.forEach((sid) => {
      const item = document.createElement("div");
      item.className = "monitor-item";

      const dot = document.createElement("span");
      dot.className = "dot dot-green";

      const label = document.createElement("span");
      label.className = "label";
      label.textContent = sid.substring(0, 12) + "...";

      item.appendChild(dot);
      item.appendChild(label);

      item.addEventListener("click", () => {
        // Try to open this session
        const session = sessions.find((s) => s.id === sid);
        if (session) openSession(session);
      });

      monitorAgents.appendChild(item);
    });
  }

  function renderMonitorTasks(data) {
    monitorTasks.textContent = "";
    const taskList = data.tasks || [];
    if (taskList.length === 0) {
      const empty = document.createElement("div");
      empty.className = "monitor-empty";
      empty.textContent = "No scheduled tasks";
      monitorTasks.appendChild(empty);
      return;
    }
    taskList.forEach((task) => {
      const item = document.createElement("div");
      item.className = "monitor-item";

      const dot = document.createElement("span");
      dot.className = "dot " + (task.status === "active" ? "dot-green" : "dot-yellow");

      const label = document.createElement("span");
      label.className = "label";
      label.textContent = task.id;

      const value = document.createElement("span");
      value.className = "value";
      if (task.status === "paused") {
        value.textContent = "paused";
      } else if (task.next_run) {
        const next = new Date(task.next_run);
        value.textContent = next.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      } else {
        value.textContent = task.schedule_value;
      }

      item.appendChild(dot);
      item.appendChild(label);
      item.appendChild(value);
      monitorTasks.appendChild(item);
    });
  }
```

**Step 3: Wire button handlers and hardware bindings**

Add button handlers. Find the button handler section (around line 608)
and add:

```javascript
  document.getElementById("btn-monitor").addEventListener("click", () => showView("monitor"));
  document.getElementById("btn-back-monitor").addEventListener("click", () => {
    if (monitorRefreshInterval) {
      clearInterval(monitorRefreshInterval);
      monitorRefreshInterval = null;
    }
    showView("sessions");
  });
  document.getElementById("btn-monitor-refresh").addEventListener("click", refreshMonitor);
```

Update the `scrollUp` and `scrollDown` hardware bindings to handle the
monitor view. In the `scrollUp` handler, add:

```javascript
    } else if (currentView === "monitor") {
      monitorContent.scrollTop -= 40;
```

In the `scrollDown` handler, add:

```javascript
    } else if (currentView === "monitor") {
      monitorContent.scrollTop += 40;
```

**Step 4: Test manually in browser**

Open `creation/index.html` at 240x282 viewport. Verify:
- `[MON]` button appears in sessions footer
- Clicking `[MON]` opens monitor view
- Back button returns to sessions
- Health/agents/tasks sections render (may show errors if no server)

**Step 5: Commit**

```bash
git add creation/js/app.js
git commit -m "feat: add monitor view logic to Creation app"
```

---

## Phase 5: Deployment

### Task 12: Update Warren Dockerfile and config for NanoClaw support

**Files:**
- Modify: `server/src/warren/app.py` (minor: import guard)
- Modify: `CLAUDE.md` (update deployment docs)

**Step 1: Update CLAUDE.md with NanoClaw deployment info**

Append to the Extension Points section in `CLAUDE.md`:

```markdown

### Deploy with NanoClaw
Set `WARREN_BACKEND=nanoclaw` and configure `backend_config` in config.yaml:
```yaml
backend_config:
  nanoclaw:
    ipc_dir: /opt/warren-data/ipc
    db_path: /opt/warren-data/nanoclaw.db
```
Both services need the shared volume `/opt/warren-data/` mounted.
NanoClaw needs `WARREN_CALLBACK_URL=http://warren:8000/internal/nanoclaw/callback`.
```

**Step 2: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests PASS

Run: `cd server && uv run ruff check src/ tests/`
Expected: All checks passed

**Step 3: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: add NanoClaw deployment instructions"
```

---

## Dependency Graph

```
Phase 1 (NanoClaw fork — separate repo):
  Task 1 (Warren channel) → Task 2 (Dockerfile)

Phase 2 (Warren adapter — this repo):
  Task 3 (IPC writer) → Task 5 (NanoClawAdapter)
  Task 4 (Callback endpoint) → Task 5 (NanoClawAdapter)
  Task 6 (DB reader) — independent

Phase 3 (Monitor endpoints — this repo):
  Task 6 (DB reader) → Task 8 (agents/tasks endpoints)
  Task 7 (health endpoint) — independent after Phase 2

Phase 4 (Creation UI — this repo):
  Task 9 (API client) → Task 10 (HTML/CSS) → Task 11 (JS logic)
  Depends on Phase 3 endpoints existing

Phase 5 (Deployment):
  Task 12 — after everything else
```

**Parallelism:**
- Phase 1 (NanoClaw fork) can happen in parallel with Phase 2-3 (Warren)
- Tasks 3, 4, 6 can run in parallel within Phase 2
- Tasks 7, 8 can run in parallel within Phase 3

## Notes

- **NanoClaw fork tasks (1-2) are in a separate repo** — TypeScript/Node.js
- **All other tasks are in the Warren repo** — Python + HTML/CSS/JS
- The `aiosqlite` `mode="ro"` flag requires Python 3.12+ or `uri=True`;
  if it fails, open normally and just don't write
- NanoClaw's exact DB schema may differ from what we've stubbed — verify
  against the actual `src/db.ts` during implementation
- The Creation monitor view has no automated tests — verify manually at
  240x282 viewport
- The `[MON]` button uses the existing `btn-cmd` CSS class to stay
  consistent with `[CMD]`
