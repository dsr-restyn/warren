# Warren Universal AI Gateway Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Refactor Warren from a tightly-coupled Claude CLI wrapper into a universal AI gateway with pluggable backend adapters, then add AI-native skills for self-setup, customization, and debugging.

**Architecture:** Message-based BackendAdapter protocol. DirectAdapter wraps existing ClaudeRunner. NanoClawAdapter (stub) prepares for file-based IPC integration. Global event pump in app.py replaces per-session background tasks. AI-native skills in `.claude/skills/`.

**Tech Stack:** Python 3.11, FastAPI, aiosqlite, pydantic-settings, asyncio

**Design Doc:** `docs/plans/2026-02-20-warren-gateway-design.md`

---

## Phase 1: Backend Adapter Interface

### Task 1: Define adapter types (protocol, messages, events)

**Files:**
- Create: `server/src/warren/adapters/__init__.py`
- Create: `server/tests/test_adapters.py`

**Step 1: Write failing tests**

Create `server/tests/test_adapters.py`:

```python
"""Tests for backend adapter types."""


def test_backend_message_defaults():
    from warren.adapters import BackendMessage

    msg = BackendMessage(kind="new_session")
    assert msg.kind == "new_session"
    assert msg.session_id is None
    assert msg.payload == {}


def test_backend_event_creation():
    from warren.adapters import BackendEvent

    event = BackendEvent(kind="text", session_id="abc", data={"content": "hello"})
    assert event.kind == "text"
    assert event.session_id == "abc"
    assert event.data["content"] == "hello"


def test_backend_message_with_payload():
    from warren.adapters import BackendMessage

    msg = BackendMessage(
        kind="new_session",
        session_id="abc",
        payload={"message": "hello", "repo": "test"},
    )
    assert msg.session_id == "abc"
    assert msg.payload["message"] == "hello"
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_adapters.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'warren.adapters'`

**Step 3: Write minimal implementation**

Create `server/src/warren/adapters/__init__.py`:

```python
"""Backend adapter interface for Warren.

Warren uses a message-based adapter protocol to communicate with AI backends.
Send BackendMessages in, receive BackendEvents out. The adapter translates
between Warren's vocabulary and whatever the backend speaks.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class BackendMessage:
    """Message sent from Warren to a backend adapter."""

    kind: str  # "new_session", "user_message", "cancel"
    session_id: str | None = None
    payload: dict = field(default_factory=dict)


@dataclass
class BackendEvent:
    """Event emitted by a backend adapter back to Warren."""

    kind: str  # "text", "tool", "result", "status", "error"
    session_id: str
    data: dict = field(default_factory=dict)


@runtime_checkable
class BackendAdapter(Protocol):
    """Protocol that all backend adapters must satisfy."""

    async def send(self, message: BackendMessage) -> None: ...
    def events(self) -> AsyncIterator[BackendEvent]: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_adapters.py -v`
Expected: 3 passed

**Step 5: Commit**

```bash
git add server/src/warren/adapters/__init__.py server/tests/test_adapters.py
git commit -m "feat: add backend adapter protocol and message types"
```

---

### Task 2: Implement DirectAdapter

**Files:**
- Create: `server/src/warren/adapters/direct.py`
- Modify: `server/tests/test_adapters.py`

**Step 1: Write failing tests**

Append to `server/tests/test_adapters.py`:

```python
import asyncio
from unittest.mock import patch

import pytest


class TestDirectAdapter:
    async def test_new_session_produces_events(self):
        from warren.adapters import BackendMessage
        from warren.adapters.direct import DirectAdapter

        adapter = DirectAdapter(claude_bin="claude")

        events_to_yield = [
            {"type": "status", "state": "working"},
            {"type": "text", "content": "Hello"},
            {"type": "result", "summary": "Done", "session_id": "claude-123"},
            {"type": "status", "state": "waiting"},
        ]

        async def mock_run(**kwargs):
            for e in events_to_yield:
                yield e

        with patch.object(adapter._runner, "run", side_effect=mock_run):
            await adapter.send(BackendMessage(
                kind="new_session",
                session_id="test-session",
                payload={"message": "hello", "repo_path": "/tmp/test"},
            ))

            collected = []
            async for event in adapter.events():
                collected.append(event)
                if event.kind == "status" and event.data.get("state") == "waiting":
                    break

        assert len(collected) == 4
        assert all(e.session_id == "test-session" for e in collected)
        assert collected[0].kind == "status"
        assert collected[1].kind == "text"
        assert collected[2].kind == "result"
        assert collected[3].kind == "status"

    async def test_user_message_passes_resume_id(self):
        from warren.adapters import BackendMessage
        from warren.adapters.direct import DirectAdapter

        adapter = DirectAdapter(claude_bin="claude")
        captured = {}

        async def mock_run(**kwargs):
            captured.update(kwargs)
            yield {"type": "status", "state": "working"}
            yield {"type": "status", "state": "waiting"}

        with patch.object(adapter._runner, "run", side_effect=mock_run):
            await adapter.send(BackendMessage(
                kind="user_message",
                session_id="test-session",
                payload={
                    "message": "continue",
                    "repo_path": "/tmp/test",
                    "resume_session_id": "claude-abc",
                },
            ))

            # Drain events
            async for event in adapter.events():
                if event.kind == "status" and event.data.get("state") == "waiting":
                    break

        assert captured["resume_session_id"] == "claude-abc"

    async def test_cancel_removes_task(self):
        from warren.adapters import BackendMessage
        from warren.adapters.direct import DirectAdapter

        adapter = DirectAdapter(claude_bin="claude")

        # Manually create a tracked task
        async def long_running():
            await asyncio.sleep(100)

        adapter._tasks["test-session"] = asyncio.create_task(long_running())

        await adapter.send(BackendMessage(kind="cancel", session_id="test-session"))
        assert "test-session" not in adapter._tasks

    async def test_error_produces_error_event(self):
        from warren.adapters import BackendMessage
        from warren.adapters.direct import DirectAdapter

        adapter = DirectAdapter(claude_bin="claude")

        async def mock_run(**kwargs):
            raise FileNotFoundError("/tmp/missing")
            yield  # make it a generator  # noqa: RUF027

        with patch.object(adapter._runner, "run", side_effect=mock_run):
            await adapter.send(BackendMessage(
                kind="new_session",
                session_id="test-session",
                payload={"message": "hello", "repo_path": "/tmp/missing"},
            ))

            collected = []
            async for event in adapter.events():
                collected.append(event)
                if event.kind == "status" and event.data.get("state") == "waiting":
                    break

        assert any(e.kind == "error" for e in collected)
        assert collected[-1].kind == "status"
        assert collected[-1].data["state"] == "waiting"

    async def test_stop_cancels_all_tasks(self):
        from warren.adapters.direct import DirectAdapter

        adapter = DirectAdapter(claude_bin="claude")

        async def long_running():
            await asyncio.sleep(100)

        adapter._tasks["a"] = asyncio.create_task(long_running())
        adapter._tasks["b"] = asyncio.create_task(long_running())

        await adapter.stop()
        assert len(adapter._tasks) == 0
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_adapters.py::TestDirectAdapter -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'warren.adapters.direct'`

**Step 3: Write implementation**

Create `server/src/warren/adapters/direct.py`:

```python
"""Direct backend adapter -- runs Claude CLI via subprocess.

Wraps the existing ClaudeRunner, adapting its async-generator interface
to the message/event BackendAdapter protocol.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from warren.adapters import BackendEvent, BackendMessage
from warren.claude_runner import ClaudeRunner

logger = logging.getLogger(__name__)


class DirectAdapter:
    """Backend adapter that runs Claude CLI directly via subprocess."""

    def __init__(self, claude_bin: str = "claude", max_concurrent: int = 4):
        self._runner = ClaudeRunner(claude_bin=claude_bin, max_concurrent=max_concurrent)
        self._event_queue: asyncio.Queue[BackendEvent] = asyncio.Queue()
        self._tasks: dict[str, asyncio.Task] = {}

    async def start(self) -> None:
        """No-op for direct adapter (no external connections)."""

    async def stop(self) -> None:
        """Cancel all running sessions."""
        for task in self._tasks.values():
            task.cancel()
        self._tasks.clear()

    async def send(self, message: BackendMessage) -> None:
        """Handle an incoming message from Warren."""
        if message.kind in ("new_session", "user_message"):
            self._spawn_run(message)
        elif message.kind == "cancel":
            task = self._tasks.pop(message.session_id, None)
            if task:
                task.cancel()

    async def events(self) -> AsyncIterator[BackendEvent]:
        """Yield events from all running sessions."""
        while True:
            event = await self._event_queue.get()
            yield event

    def _spawn_run(self, message: BackendMessage) -> None:
        """Start a Claude CLI subprocess for a session."""
        session_id = message.session_id
        payload = message.payload

        async def _run() -> None:
            try:
                async for event in self._runner.run(
                    message=payload["message"],
                    repo_path=payload["repo_path"],
                    resume_session_id=payload.get("resume_session_id"),
                    model=payload.get("model", ""),
                    append_system_prompt=payload.get("append_system_prompt", ""),
                ):
                    await self._event_queue.put(
                        BackendEvent(
                            kind=event["type"],
                            session_id=session_id,
                            data=event,
                        )
                    )
            except FileNotFoundError as exc:
                repo_path = payload.get("repo_path", "unknown")
                await self._event_queue.put(BackendEvent(
                    kind="error",
                    session_id=session_id,
                    data={"type": "error", "message": f"Repo not found: {exc.filename or repo_path}"},
                ))
                await self._event_queue.put(BackendEvent(
                    kind="status",
                    session_id=session_id,
                    data={"type": "status", "state": "waiting"},
                ))
            except Exception as exc:
                logger.exception("Direct adapter: session %s failed", session_id)
                await self._event_queue.put(BackendEvent(
                    kind="error",
                    session_id=session_id,
                    data={"type": "error", "message": str(exc)},
                ))
                await self._event_queue.put(BackendEvent(
                    kind="status",
                    session_id=session_id,
                    data={"type": "status", "state": "waiting"},
                ))
            finally:
                self._tasks.pop(session_id, None)

        self._tasks[session_id] = asyncio.create_task(_run())
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_adapters.py -v`
Expected: 8 passed (3 type tests + 5 DirectAdapter tests)

**Step 5: Run all existing tests to verify no regressions**

Run: `cd server && uv run pytest tests/ -v`
Expected: All existing tests still pass (no changes to existing code)

**Step 6: Commit**

```bash
git add server/src/warren/adapters/direct.py server/tests/test_adapters.py
git commit -m "feat: add DirectAdapter wrapping ClaudeRunner"
```

---

### Task 3: Add backend selection to config

**Files:**
- Modify: `server/src/warren/config.py`
- Modify: `server/tests/test_config.py`

**Step 1: Write failing tests**

Append to `server/tests/test_config.py`:

```python
def test_settings_backend_defaults():
    """Settings defaults to 'direct' backend."""
    from warren.config import Settings

    s = Settings(anthropic_api_key="sk-test")
    assert s.backend == "direct"
    assert s.data_dir == "data"


def test_config_with_backend_config(tmp_path):
    """backend_config section parsed from YAML."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
        "backend_config": {
            "direct": {"claude_bin": "claude", "max_concurrent": 2},
            "nanoclaw": {"ipc_dir": "/opt/warren-data/ipc"},
        },
    }))

    config = load_config(str(config_file))
    assert config.backend_config["direct"]["claude_bin"] == "claude"
    assert config.backend_config["nanoclaw"]["ipc_dir"] == "/opt/warren-data/ipc"


def test_config_without_backend_config(tmp_path):
    """backend_config is optional -- defaults to empty dict."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
    }))

    config = load_config(str(config_file))
    assert config.backend_config == {}
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_config.py::test_settings_backend_defaults tests/test_config.py::test_config_with_backend_config tests/test_config.py::test_config_without_backend_config -v`
Expected: FAIL — `AttributeError: 'Settings' object has no attribute 'backend'`

**Step 3: Add fields to config models**

In `server/src/warren/config.py`, add to `WarrenConfig`:

```python
backend_config: dict[str, dict] = {}
```

Add to `Settings`:

```python
backend: str = "direct"
data_dir: str = "data"
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: All config tests pass

**Step 5: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests pass

**Step 6: Commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: add backend selection to config"
```

---

### Task 4: Wire adapter into app.py

This is the critical refactoring task. Replace `ClaudeRunner` usage in `app.py`
with the adapter interface. Add a global event pump.

**Files:**
- Modify: `server/src/warren/app.py`
- Modify: `server/tests/test_app.py`

**Step 1: Add adapter factory function to app.py**

Add after the existing imports in `server/src/warren/app.py`:

```python
from warren.adapters import BackendAdapter, BackendEvent, BackendMessage
from warren.adapters.direct import DirectAdapter
```

Add a factory function (before `create_app`):

```python
def create_adapter(settings: Settings, config) -> DirectAdapter:
    """Create the backend adapter based on settings."""
    if settings.backend == "direct":
        backend_cfg = config.backend_config.get("direct", {})
        return DirectAdapter(
            claude_bin=backend_cfg.get("claude_bin", settings.claude_bin),
            max_concurrent=backend_cfg.get("max_concurrent", config.max_concurrent_sessions),
        )
    raise ValueError(f"Unknown backend: {settings.backend}")
```

**Step 2: Add event pump function**

Add in `server/src/warren/app.py` (before `create_app`):

```python
async def event_pump(
    adapter: BackendAdapter,
    event_queues: dict[str, asyncio.Queue],
    db: Database,
) -> None:
    """Route backend events to per-session SSE queues."""
    async for event in adapter.events():
        queue = event_queues.get(event.session_id)
        if queue:
            await queue.put(event.data)
            if (
                event.kind == "result"
                and event.data.get("session_id")
            ):
                await db.update_claude_session_id(
                    event.session_id, event.data["session_id"]
                )
```

**Step 3: Update lifespan**

Replace the `ClaudeRunner` setup in the `lifespan` context manager:

Before (lines 73-77):
```python
        app.state.runner = ClaudeRunner(
            claude_bin=settings.claude_bin,
            max_concurrent=config.max_concurrent_sessions,
        )
```

After:
```python
        adapter = create_adapter(settings, config)
        await adapter.start()
        app.state.adapter = adapter
```

Also replace (line 79):
```python
        # session_id -> asyncio.Queue for SSE events
        app.state.event_queues: dict[str, asyncio.Queue] = {}
```

With:
```python
        app.state.event_queues: dict[str, asyncio.Queue] = {}

        pump_task = asyncio.create_task(event_pump(
            adapter, app.state.event_queues, db,
        ))
```

Update teardown (around line 91). Before:
```python
        lifecycle_task.cancel()
```

After:
```python
        pump_task.cancel()
        lifecycle_task.cancel()
        await adapter.stop()
```

**Step 4: Update create_session endpoint**

Replace the `_run` background task in `create_session` (lines 330-374).

Before:
```python
        runner: ClaudeRunner = request.app.state.runner
        queues: dict[str, asyncio.Queue] = request.app.state.event_queues

        session_id = uuid.uuid4().hex
        name = body.name or f"{body.repo} session"
        await db.create_session(session_id, name, body.repo)
        await db.save_message(session_id, body.message)

        # Create event queue and run Claude in background (non-blocking)
        queue: asyncio.Queue = asyncio.Queue()
        queues[session_id] = queue

        async def _run():
            try:
                async for event in runner.run(
                    message=body.message,
                    repo_path=repo_path,
                    model=repo_config.model,
                    append_system_prompt=repo_config.append_system_prompt,
                ):
                    await queue.put(event)
                    if (
                        event.get("type") == "result"
                        and event.get("session_id")
                    ):
                        await db.update_claude_session_id(
                            session_id, event["session_id"]
                        )
            except FileNotFoundError as e:
                await queue.put({
                    "type": "error",
                    "message": f"Repo not found: {e.filename or repo_path}",
                })
                await queue.put({"type": "status", "state": "waiting"})
            except Exception as e:
                logger.exception("Claude runner failed")
                await queue.put({
                    "type": "error",
                    "message": str(e),
                })
                await queue.put({"type": "status", "state": "waiting"})

        asyncio.create_task(_run())
        return {"session_id": session_id, "name": name, "repo": body.repo}
```

After:
```python
        adapter = request.app.state.adapter
        queues: dict[str, asyncio.Queue] = request.app.state.event_queues

        session_id = uuid.uuid4().hex
        name = body.name or f"{body.repo} session"
        await db.create_session(session_id, name, body.repo)
        await db.save_message(session_id, body.message)

        queues[session_id] = asyncio.Queue()

        await adapter.send(BackendMessage(
            kind="new_session",
            session_id=session_id,
            payload={
                "message": body.message,
                "repo_path": repo_path,
                "model": repo_config.model,
                "append_system_prompt": repo_config.append_system_prompt,
            },
        ))

        return {"session_id": session_id, "name": name, "repo": body.repo}
```

**Step 5: Update send_message endpoint**

Replace the `_run` background task in `send_message` (lines 376-429).

Before:
```python
        runner: ClaudeRunner = request.app.state.runner
        queues: dict[str, asyncio.Queue] = request.app.state.event_queues
        ...
        claude_sid = session.get("claude_session_id")

        async def _run():
            try:
                async for event in runner.run(
                    message=body.message,
                    repo_path=repo_path,
                    resume_session_id=claude_sid,
                    model=repo_config.model,
                    append_system_prompt=repo_config.append_system_prompt,
                ):
                    await queue.put(event)
                    ...
            except Exception as e:
                ...

        asyncio.create_task(_run())
        return {"status": "streaming", "session_id": session_id}
```

After:
```python
        adapter = request.app.state.adapter
        queues: dict[str, asyncio.Queue] = request.app.state.event_queues

        if session_id not in queues:
            queues[session_id] = asyncio.Queue()

        await db.touch(session_id)
        await db.save_message(session_id, body.message)
        await db.update_status(session_id, "active")

        claude_sid = session.get("claude_session_id")

        await adapter.send(BackendMessage(
            kind="user_message",
            session_id=session_id,
            payload={
                "message": body.message,
                "repo_path": repo_path,
                "resume_session_id": claude_sid,
                "model": repo_config.model,
                "append_system_prompt": repo_config.append_system_prompt,
            },
        ))

        return {"status": "streaming", "session_id": session_id}
```

**Step 6: Update delete_session endpoint**

Add cancel message. After `queues.pop(session_id, None)`:

```python
        adapter = request.app.state.adapter
        await adapter.send(BackendMessage(kind="cancel", session_id=session_id))
```

**Step 7: Remove ClaudeRunner import**

Remove from app.py imports:
```python
from warren.claude_runner import ClaudeRunner
```

**Step 8: Update test fixture**

In `server/tests/test_app.py`, update the `client` fixture.

Replace (line 50):
```python
    app.state.runner = ClaudeRunner(claude_bin="claude", max_concurrent=2)
```

With:
```python
    from warren.adapters.direct import DirectAdapter
    adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)
    await adapter.start()
    app.state.adapter = adapter
```

Remove the `ClaudeRunner` import from the fixture (line 14):
```python
    from warren.claude_runner import ClaudeRunner
```

**Step 9: Update TestRepoConfig test**

Replace `test_create_session_passes_model_to_runner` (lines 383-401):

Before:
```python
    async def test_create_session_passes_model_to_runner(self, authed_client):
        captured = {}

        async def mock_run(*args, **kwargs):
            captured.update(kwargs)
            yield {"type": "status", "state": "working"}
            yield {"type": "result", "session_id": "mock-123", "summary": "Done"}
            yield {"type": "status", "state": "waiting"}

        with patch("warren.app.ClaudeRunner.run", side_effect=mock_run):
            resp = await authed_client.post("/sessions", json={
                "repo": "test-repo",
                "message": "hello",
            })
            assert resp.status_code == 200

        assert captured.get("model") == "opus"
        assert "test system prompt" in captured.get("append_system_prompt", "")
```

After:
```python
    async def test_create_session_passes_config_to_adapter(self, authed_client):
        captured_messages = []
        original_send = authed_client.app.state.adapter.send

        async def mock_send(message):
            captured_messages.append(message)

        with patch.object(authed_client.app.state.adapter, "send", side_effect=mock_send):
            resp = await authed_client.post("/sessions", json={
                "repo": "test-repo",
                "message": "hello",
            })
            assert resp.status_code == 200

        assert len(captured_messages) == 1
        msg = captured_messages[0]
        assert msg.payload["model"] == "opus"
        assert "test system prompt" in msg.payload.get("append_system_prompt", "")
```

**Step 10: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests pass

**Step 11: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: No errors (fix any import ordering issues)

**Step 12: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "refactor: wire BackendAdapter into app.py, replace direct ClaudeRunner usage"
```

---

### Task 5: Add NanoClaw adapter stub

**Files:**
- Create: `server/src/warren/adapters/nanoclaw.py`
- Modify: `server/tests/test_adapters.py`
- Modify: `server/src/warren/app.py` (adapter factory)

**Step 1: Write test**

Append to `server/tests/test_adapters.py`:

```python
class TestNanoClawAdapter:
    async def test_instantiation(self):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir="/tmp/ipc")
        assert adapter._ipc_dir == "/tmp/ipc"

    async def test_send_raises_not_implemented(self):
        from warren.adapters import BackendMessage
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir="/tmp/ipc")
        with pytest.raises(NotImplementedError):
            await adapter.send(BackendMessage(kind="new_session", session_id="x"))
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_adapters.py::TestNanoClawAdapter -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Write stub implementation**

Create `server/src/warren/adapters/nanoclaw.py`:

```python
"""NanoClaw backend adapter -- file-based IPC with NanoClaw.

Stub implementation. Full IPC integration requires studying NanoClaw's
src/ipc.ts protocol and implementing file-based message passing.

See: https://github.com/qwibitai/nanoclaw
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from warren.adapters import BackendEvent, BackendMessage


class NanoClawAdapter:
    """Backend adapter that communicates with NanoClaw via file-based IPC."""

    def __init__(self, ipc_dir: str):
        self._ipc_dir = ipc_dir

    async def start(self) -> None:
        raise NotImplementedError("NanoClaw adapter not yet implemented")

    async def stop(self) -> None:
        raise NotImplementedError("NanoClaw adapter not yet implemented")

    async def send(self, message: BackendMessage) -> None:
        raise NotImplementedError("NanoClaw adapter not yet implemented")

    async def events(self) -> AsyncIterator[BackendEvent]:
        raise NotImplementedError("NanoClaw adapter not yet implemented")
        yield  # pragma: no cover
```

**Step 4: Update adapter factory in app.py**

In `server/src/warren/app.py`, update `create_adapter`:

```python
def create_adapter(settings: Settings, config):
    """Create the backend adapter based on settings."""
    if settings.backend == "direct":
        backend_cfg = config.backend_config.get("direct", {})
        return DirectAdapter(
            claude_bin=backend_cfg.get("claude_bin", settings.claude_bin),
            max_concurrent=backend_cfg.get("max_concurrent", config.max_concurrent_sessions),
        )
    if settings.backend == "nanoclaw":
        from warren.adapters.nanoclaw import NanoClawAdapter
        backend_cfg = config.backend_config.get("nanoclaw", {})
        return NanoClawAdapter(ipc_dir=backend_cfg.get("ipc_dir", "data/ipc"))
    raise ValueError(f"Unknown backend: {settings.backend}")
```

**Step 5: Run tests**

Run: `cd server && uv run pytest tests/test_adapters.py -v`
Expected: All adapter tests pass

**Step 6: Commit**

```bash
git add server/src/warren/adapters/nanoclaw.py server/tests/test_adapters.py server/src/warren/app.py
git commit -m "feat: add NanoClaw adapter stub"
```

---

## Phase 2: AI-Native Foundation (Skills)

Skills have no code dependencies. They are documentation + scripts that guide
Claude Code through complex operations on Warren itself.

### Task 6: Create /setup skill

**Files:**
- Create: `.claude/skills/setup/SKILL.md`
- Create: `.claude/skills/setup/scripts/01-check-env.sh`
- Create: `.claude/skills/setup/scripts/02-install-deps.sh`
- Create: `.claude/skills/setup/scripts/03-configure.sh`
- Create: `.claude/skills/setup/scripts/04-verify.sh`

**Step 1: Write SKILL.md**

Create `.claude/skills/setup/SKILL.md`:

```markdown
---
name: setup
description: Deploy Warren on a VPS with AI-guided setup. Checks environment, installs dependencies, configures services, and verifies end-to-end.
---

# Warren Setup

Deploy Warren to a Linux VPS. This skill guides you through the full process,
fixing problems as they arise.

**Principle:** Fix it. Don't tell the user to go fix it themselves — unless it
genuinely requires their manual action (API keys, domain config).

## Prerequisites

Before starting, ask the user for:
- Target VPS hostname or confirm we're running on the target machine
- Whether they use Dokploy, systemd, or docker-compose for deployment
- Their Anthropic API key (if not already set)

## Step 1: Check Environment

Run `bash .claude/skills/setup/scripts/01-check-env.sh` and parse the JSON
output. For each component:

- **ok**: Move on
- **missing**: Install it (see Step 2)
- **outdated**: Upgrade it

Required components: Python 3.11+, uv, Node.js 22+, Docker, git

## Step 2: Install Dependencies

Run `bash .claude/skills/setup/scripts/02-install-deps.sh` for any missing
components. If a package manager isn't available, install the appropriate one
first.

Then install Warren's Python dependencies:
```
cd server && uv sync
```

## Step 3: Configure

Run `bash .claude/skills/setup/scripts/03-configure.sh` to check for existing
configuration. Then:

1. **config.yaml** — Create or update with repo paths. Ask the user which
   repos they want Warren to manage.
2. **.env** — Set `WARREN_ANTHROPIC_API_KEY`, `WARREN_ADMIN_TOKEN` (generate
   if not set), `WARREN_BACKEND` (direct or nanoclaw).
3. **Deployment** — Based on their deployment method:
   - Dokploy: guide service creation, volume mounts, env vars
   - systemd: create service unit file
   - docker-compose: create compose.yaml

## Step 4: Verify

Run `bash .claude/skills/setup/scripts/04-verify.sh` and parse the JSON
output. For each component:

- **ok**: Report success
- **error**: Diagnose and fix, then re-run verification

Required checks: Warren starts, health endpoint responds, config loads, at
least one repo is accessible.

## Troubleshooting

If any step fails:
1. Read the error output carefully
2. Check common causes (permissions, ports in use, missing env vars)
3. Fix the issue
4. Re-run the failing step
5. If stuck after 2 attempts, ask the user for help
```

**Step 2: Write check scripts**

Create `.claude/skills/setup/scripts/01-check-env.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

check() {
    local name="$1" cmd="$2" min_version="${3:-}"
    if command -v "$cmd" &>/dev/null; then
        version=$("$cmd" --version 2>&1 | head -1 || echo "unknown")
        echo "{\"component\":\"$name\",\"status\":\"ok\",\"version\":\"$version\"}"
    else
        echo "{\"component\":\"$name\",\"status\":\"missing\"}"
    fi
}

check "python" "python3" "3.11"
check "uv" "uv"
check "node" "node" "22"
check "docker" "docker"
check "git" "git"
```

Create `.claude/skills/setup/scripts/02-install-deps.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

# Detect OS
if [ -f /etc/os-release ]; then
    . /etc/os-release
    echo "{\"component\":\"os\",\"status\":\"ok\",\"distro\":\"$ID\",\"version\":\"$VERSION_ID\"}"
else
    echo "{\"component\":\"os\",\"status\":\"error\",\"detail\":\"Cannot detect OS\"}"
    exit 1
fi

# Install uv if missing
if ! command -v uv &>/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    echo "{\"component\":\"uv\",\"status\":\"installed\"}"
fi

# Install project deps
cd "$(dirname "$0")/../../.." || exit 1
if [ -d server ]; then
    cd server && uv sync
    echo "{\"component\":\"warren_deps\",\"status\":\"ok\"}"
fi
```

Create `.claude/skills/setup/scripts/03-configure.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"

# Check existing config
if [ -f "$PROJECT_ROOT/server/config.yaml" ]; then
    echo "{\"component\":\"config\",\"status\":\"ok\",\"path\":\"$PROJECT_ROOT/server/config.yaml\"}"
else
    echo "{\"component\":\"config\",\"status\":\"missing\",\"path\":\"$PROJECT_ROOT/server/config.yaml\"}"
fi

# Check .env
if [ -f "$PROJECT_ROOT/server/.env" ]; then
    echo "{\"component\":\"env\",\"status\":\"ok\"}"
else
    echo "{\"component\":\"env\",\"status\":\"missing\"}"
fi
```

Create `.claude/skills/setup/scripts/04-verify.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

# Check if Warren is running by hitting health endpoint
WARREN_PORT="${WARREN_PORT:-4030}"

if curl -sf "http://localhost:$WARREN_PORT/health" >/dev/null 2>&1; then
    echo "{\"component\":\"warren\",\"status\":\"ok\"}"
else
    echo "{\"component\":\"warren\",\"status\":\"error\",\"detail\":\"Health endpoint not responding on port $WARREN_PORT\"}"
fi
```

**Step 3: Make scripts executable and commit**

```bash
chmod +x .claude/skills/setup/scripts/*.sh
git add .claude/skills/setup/
git commit -m "feat: add /setup skill for AI-guided deployment"
```

---

### Task 7: Create /customize skill

**Files:**
- Create: `.claude/skills/customize/SKILL.md`

**Step 1: Write SKILL.md**

Create `.claude/skills/customize/SKILL.md`:

```markdown
---
name: customize
description: Modify Warren to fit your needs. Add endpoints, change behavior, configure backends, extend the UI.
---

# Customize Warren

This skill handles any open-ended customization request. Understand the
request, plan changes, implement, test.

## Warren Architecture

Before making changes, understand the codebase:

- `server/src/warren/app.py` — FastAPI app factory, all endpoints, SSE streaming
- `server/src/warren/adapters/` — Backend adapter interface and implementations
  - `__init__.py` — BackendAdapter protocol, BackendMessage, BackendEvent types
  - `direct.py` — DirectAdapter (bare Claude CLI via subprocess)
  - `nanoclaw.py` — NanoClawAdapter stub (file-based IPC)
- `server/src/warren/claude_runner.py` — Claude CLI subprocess management
- `server/src/warren/config.py` — pydantic-settings (env) + YAML config
- `server/src/warren/db.py` — SQLite via aiosqlite
- `server/src/warren/lifecycle.py` — Background session lifecycle sweep
- `server/src/warren/auth.py` — QR pairing, device tokens
- `creation/` — R1 WebView UI (vanilla HTML/CSS/JS, 240x282 viewport)

## Process

1. **Understand** — Read the relevant source files. Check CLAUDE.md for
   conventions and extension points.
2. **Plan** — Describe what you'll change and why. List files to create/modify.
3. **Test first** — Write a failing test for the new behavior.
4. **Implement** — Write minimal code to make the test pass.
5. **Verify** — Run `cd server && uv run pytest tests/ -v` and
   `cd server && uv run ruff check src/ tests/`.
6. **Commit** — Small, focused commits.

## Common Customizations

### Add an API endpoint
1. Add route in `app.py` inside `create_app()`
2. Add test in `tests/test_app.py`
3. If it needs auth, use `Depends(require_auth)` or `Depends(require_admin)`

### Add a backend adapter
1. Create `server/src/warren/adapters/{name}.py` implementing `BackendAdapter`
2. Add tests in `tests/test_adapters.py`
3. Register in `create_adapter()` in `app.py`
4. Add config section to `backend_config` in config.yaml

### Modify R1 UI
1. Edit files in `creation/` (vanilla HTML/CSS/JS)
2. Viewport is 240x282 pixels — design for this exact size
3. Test in browser at that resolution

### Change config
1. Add pydantic model fields in `config.py`
2. Add tests in `tests/test_config.py`
3. Update CLAUDE.md if it's an extension point
```

**Step 2: Commit**

```bash
git add .claude/skills/customize/
git commit -m "feat: add /customize skill for AI-driven extensibility"
```

---

### Task 8: Create /debug skill

**Files:**
- Create: `.claude/skills/debug/SKILL.md`

**Step 1: Write SKILL.md**

Create `.claude/skills/debug/SKILL.md`:

```markdown
---
name: debug
description: Diagnose and fix Warren issues. Adapter failures, session problems, networking, configuration.
---

# Debug Warren

Systematic troubleshooting for Warren. Run diagnostics, parse output, fix
issues automatically.

**Principle:** Fix it. Don't tell the user to go fix it themselves.

## Diagnostic Steps

### 1. Check service health
```bash
curl -sf http://localhost:${WARREN_PORT:-4030}/health
```
If this fails, Warren isn't running. Check:
- Process running: `pgrep -f "warren"` or `docker ps`
- Port in use: `ss -tlnp | grep ${WARREN_PORT:-4030}`
- Logs: `journalctl -u warren --since "5 minutes ago"` or docker logs

### 2. Check configuration
```bash
cd server && uv run python -c "
from warren.config import Settings, load_config
s = Settings()
print(f'Backend: {s.backend}')
print(f'DB: {s.db}')
print(f'Config: {s.config}')
c = load_config(s.config)
print(f'Repos: {list(c.repos.keys())}')
print(f'Backend config: {c.backend_config}')
"
```

### 3. Check adapter connectivity
For direct backend:
- Verify `claude` binary exists: `which claude`
- Test Claude CLI: `claude --version`
- Check API key: verify `ANTHROPIC_API_KEY` is set

For NanoClaw backend:
- Check IPC directory exists and is writable
- Check NanoClaw process is running
- Check Docker socket is accessible

### 4. Check database
```bash
cd server && uv run python -c "
import asyncio, aiosqlite
async def check():
    db = await aiosqlite.connect('warren.db')
    tables = await (await db.execute(
        \"SELECT name FROM sqlite_master WHERE type='table'\"
    )).fetchall()
    print(f'Tables: {[t[0] for t in tables]}')
    sessions = await (await db.execute(
        'SELECT count(*), status FROM sessions GROUP BY status'
    )).fetchall()
    print(f'Sessions: {dict(sessions)}')
    await db.close()
asyncio.run(check())
"
```

### 5. Check session streaming
If SSE isn't working:
- Verify event queue exists for the session
- Check adapter is producing events
- Test with curl: `curl -N -H "Authorization: Bearer TOKEN" http://localhost:4030/sessions/SID/stream`

## Common Issues

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| 401 on all endpoints | Invalid device token | Re-pair via /admin |
| Session stays "working" | Claude subprocess hung | Check adapter tasks, kill stale processes |
| No SSE events | Event pump not running | Check logs for pump errors, restart |
| Config not loading | YAML syntax error | Validate with `python -c "import yaml; yaml.safe_load(open('config.yaml'))"` |
| Port already in use | Another instance running | `kill $(lsof -t -i:4030)` or change port |
```

**Step 2: Commit**

```bash
git add .claude/skills/debug/
git commit -m "feat: add /debug skill for AI-guided troubleshooting"
```

---

### Task 9: Expand CLAUDE.md with extension points

**Files:**
- Modify: `CLAUDE.md`

**Step 1: Add extension points section**

Append to `CLAUDE.md`:

```markdown

## Extension Points

### Add a backend adapter
Create `server/src/warren/adapters/{name}.py` implementing the `BackendAdapter`
protocol from `warren.adapters`. Register it in `create_adapter()` in `app.py`.
Add backend-specific config under `backend_config` in config.yaml.

### Add an API endpoint
Add a route inside `create_app()` in `app.py`. Use `Depends(require_auth)` for
device-token auth or `Depends(require_admin)` for admin-only access.

### Add a skill
Create `.claude/skills/{name}/SKILL.md`. The skill is automatically available
to Claude Code when working in the Warren repo.

### Key abstractions
- `BackendAdapter` (`server/src/warren/adapters/__init__.py`) — protocol for AI backends
- `BackendMessage` / `BackendEvent` — message types for adapter communication
- `DirectAdapter` (`server/src/warren/adapters/direct.py`) — bare Claude CLI adapter
- `Database` (`server/src/warren/db.py`) — SQLite via aiosqlite
- `WarrenConfig` / `Settings` (`server/src/warren/config.py`) — YAML + env config
```

**Step 2: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: add extension points to CLAUDE.md"
```

---

## Dependency Graph

```
Task 1 (Adapter types)
  |
Task 2 (DirectAdapter)
  |
Task 3 (Config)
  |
Task 4 (Wire into app.py) ---- Tasks 6-9 can run in parallel
  |                              (no code dependencies)
Task 5 (NanoClaw stub)

Tasks 6-9 (Skills + CLAUDE.md) -- independent of Phase 1
```

## Notes

- **Phase 2 (skills) has no code dependencies** — can start immediately in
  parallel with Phase 1.
- `WARREN_BACKEND=direct` is default — existing deploys unaffected.
- `ClaudeRunner` and `parse_stream_line` stay unchanged — DirectAdapter wraps them.
- All existing tests must pass after every task.
- The NanoClaw adapter is a stub. Full IPC implementation is a separate
  future plan once NanoClaw is deployed alongside Warren.
