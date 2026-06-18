# Voice Channel Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a WebSocket voice endpoint to Warren that speaks the R1's OpenClaw protocol, sharing sessions with the existing Creation UI.

**Architecture:** Warren gets a `SessionBus` (pub/sub replacing single-consumer event queues), a voice WebSocket handler speaking the OpenClaw protocol, and a pairing endpoint. NanoClaw is untouched — Warren translates the voice protocol into the same adapter calls the HTTP path uses.

**Tech Stack:** Python 3.11+, FastAPI WebSocket, asyncio, pydantic, pytest, `websockets` (test client)

---

### Task 1: SessionBus

Replace the single-consumer `event_queues: dict[str, asyncio.Queue]` with a
pub/sub bus that supports multiple subscribers per session.

**Files:**
- Create: `server/src/warren/bus.py`
- Create: `server/tests/test_bus.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_bus.py
"""Tests for SessionBus pub/sub."""

import asyncio
import pytest
from warren.bus import SessionBus


@pytest.fixture
def bus():
    return SessionBus()


@pytest.mark.asyncio
async def test_single_subscriber_receives_event(bus):
    q = bus.subscribe("s1")
    await bus.publish("s1", {"type": "text", "content": "hello"})
    event = q.get_nowait()
    assert event == {"type": "text", "content": "hello"}


@pytest.mark.asyncio
async def test_multiple_subscribers_receive_same_event(bus):
    q1 = bus.subscribe("s1")
    q2 = bus.subscribe("s1")
    await bus.publish("s1", {"type": "text", "content": "hello"})
    assert q1.get_nowait() == {"type": "text", "content": "hello"}
    assert q2.get_nowait() == {"type": "text", "content": "hello"}


@pytest.mark.asyncio
async def test_unsubscribe_stops_delivery(bus):
    q = bus.subscribe("s1")
    bus.unsubscribe("s1", q)
    await bus.publish("s1", {"type": "text", "content": "hello"})
    assert q.empty()


@pytest.mark.asyncio
async def test_publish_to_nonexistent_session_is_noop(bus):
    # Should not raise
    await bus.publish("nonexistent", {"type": "text"})


@pytest.mark.asyncio
async def test_different_sessions_are_isolated(bus):
    q1 = bus.subscribe("s1")
    q2 = bus.subscribe("s2")
    await bus.publish("s1", {"type": "text", "content": "for s1"})
    assert not q1.empty()
    assert q2.empty()


@pytest.mark.asyncio
async def test_has_subscribers(bus):
    assert not bus.has_subscribers("s1")
    q = bus.subscribe("s1")
    assert bus.has_subscribers("s1")
    bus.unsubscribe("s1", q)
    assert not bus.has_subscribers("s1")


@pytest.mark.asyncio
async def test_remove_session(bus):
    q = bus.subscribe("s1")
    bus.remove_session("s1")
    assert not bus.has_subscribers("s1")
    # Queue still exists but won't receive new events
    await bus.publish("s1", {"type": "text"})
    assert q.empty()
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_bus.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'warren.bus'`

**Step 3: Implement SessionBus**

```python
# server/src/warren/bus.py
"""Pub/sub event bus for session events.

Multiple consumers (SSE, voice WS) can subscribe to the same session.
Each subscriber gets its own asyncio.Queue. Publishing broadcasts to all.
"""

from __future__ import annotations

import asyncio


class SessionBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[asyncio.Queue]] = {}

    def subscribe(self, session_id: str) -> asyncio.Queue:
        """Create and return a new subscriber queue for a session."""
        q: asyncio.Queue = asyncio.Queue()
        self._subs.setdefault(session_id, []).append(q)
        return q

    def unsubscribe(self, session_id: str, q: asyncio.Queue) -> None:
        """Remove a subscriber queue. Safe to call if already removed."""
        subs = self._subs.get(session_id, [])
        if q in subs:
            subs.remove(q)
        if not subs:
            self._subs.pop(session_id, None)

    async def publish(self, session_id: str, event: dict) -> None:
        """Send an event to all subscribers of a session."""
        for q in self._subs.get(session_id, []):
            await q.put(event)

    def has_subscribers(self, session_id: str) -> bool:
        """Check if any queues are subscribed to a session."""
        return bool(self._subs.get(session_id))

    def remove_session(self, session_id: str) -> None:
        """Remove all subscribers for a session."""
        self._subs.pop(session_id, None)
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_bus.py -v`
Expected: 7 passed

**Step 5: Commit**

```bash
git add server/src/warren/bus.py server/tests/test_bus.py
git commit -m "feat: add SessionBus pub/sub for multi-consumer event delivery"
```

---

### Task 2: Migrate app.py from event_queues to SessionBus

Replace all `event_queues` usage in `app.py` with `SessionBus`. This is a
refactor — behavior is identical from the outside, but now supports multiple
subscribers.

**Files:**
- Modify: `server/src/warren/app.py`

**Changes summary:**

1. **Lifespan** (line 148-149): Replace `app.state.event_queues: dict[str, asyncio.Queue] = {}`
   with `app.state.bus = SessionBus()`

2. **event_pump** (line 85-116): Change `queue = event_queues.get(event.session_id)` /
   `await queue.put(event.data)` to `await bus.publish(event.session_id, event.data)`.
   The DB persistence logic stays the same but uses `bus.has_subscribers()` instead of
   checking dict membership.

3. **create_session** (line 477): Replace `queues[session_id] = asyncio.Queue()` with
   `bus.subscribe(session_id)` — but we don't need the queue here yet. Actually, we just
   need the session to exist in the bus. The SSE handler will subscribe when it connects.
   Remove the queue creation entirely — SSE `stream_session` already creates/gets a queue.

4. **send_message** (lines 521-522): Remove `if session_id not in queues: queues[session_id] = asyncio.Queue()`.
   The bus handles this automatically when SSE subscribes.

5. **stream_session** (lines 557-585): Replace queue lookup with `bus.subscribe()`. Add
   cleanup via `bus.unsubscribe()` when the SSE generator exits.

6. **stop_session** (lines 600-603): Replace `queue.put()` with `bus.publish()`.

7. **delete_session** (lines 617-618): Replace `queues.pop()` with `bus.remove_session()`.

8. **nanoclaw_callback** (lines 775-819): Replace all `queue = queues.get(session_id)` /
   `await queue.put(...)` with `await bus.publish(session_id, ...)`. Remove queue existence
   checks — publishing to a session with no subscribers is a safe no-op.

9. **nanoclaw_typing** (lines 827-831): Same pattern — replace queue.put with bus.publish.

**Step 1: Apply the refactor**

In `app.py`, add import:
```python
from warren.bus import SessionBus
```

Change `event_pump` signature and body:
```python
async def event_pump(adapter, bus: SessionBus, db):
    """Route backend events to session subscribers."""
    async for event in adapter.events():
        await bus.publish(event.session_id, event.data)
        if event.kind == "result" and event.data.get("session_id"):
            await db.update_claude_session_id(event.session_id, event.data["session_id"])

        # Save assistant messages to database
        event_type = event.data.get("type")
        if event_type in ["text", "result", "tool"]:
            content = ""
            if event_type == "text":
                content = event.data.get("content", "")
            elif event_type == "result":
                content = event.data.get("summary", "")
            elif event_type == "tool":
                tool = event.data.get("action", event.data.get("tool", ""))
                detail = event.data.get(
                    "file", event.data.get("cmd", event.data.get("summary", ""))
                )
                content = f"{tool} {detail}".strip()

            if content:
                await db.save_message(
                    event.session_id,
                    content,
                    role="assistant",
                    event_type=event_type,
                    event_data=json.dumps(event.data),
                )
```

Change lifespan:
```python
app.state.bus = SessionBus()

pump_task = asyncio.create_task(
    event_pump(adapter, app.state.bus, db)
)
```

Change `create_session` — remove queue creation line (`queues[session_id] = asyncio.Queue()`).
The bus doesn't need pre-registration.

Change `send_message` — remove queue existence check block.

Change `stream_session`:
```python
bus: SessionBus = app.state.bus
queue = bus.subscribe(session_id)

# Drain stale events (for backward compat with `fresh` param)
if fresh:
    while not queue.empty():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            break

async def event_generator():
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=30.0)
                yield {
                    "event": event.get("type", "message"),
                    "data": json.dumps(event),
                }
                if event.get("type") == "status" and event.get("state") == "waiting":
                    break
            except asyncio.TimeoutError:
                yield {"event": "ping", "data": ""}
    finally:
        bus.unsubscribe(session_id, queue)

return EventSourceResponse(event_generator())
```

Change `stop_session`:
```python
bus: SessionBus = app.state.bus
await bus.publish(session_id, {"type": "status", "state": "waiting"})
```

Change `delete_session`:
```python
bus: SessionBus = app.state.bus
bus.remove_session(session_id)
```

Change `nanoclaw_callback`:
```python
bus: SessionBus = request.app.state.bus
# Replace all `queue = queues.get(session_id)` / `await queue.put(event_data)`
# with `await bus.publish(session_id, event_data)`
# Remove if-queue checks — publish to no subscribers is a no-op
```

Change `nanoclaw_typing`:
```python
bus: SessionBus = request.app.state.bus
state = "working" if is_typing else "waiting"
await bus.publish(session_id, {"type": "status", "state": state})
```

Change `monitor_agents`:
```python
# This returned list(queues.keys()). With SessionBus, expose _subs keys.
# Add a method to SessionBus:
def active_sessions(self) -> list[str]:
    return list(self._subs.keys())
```

Then in the endpoint:
```python
bus: SessionBus = request.app.state.bus
return {"active_sessions": bus.active_sessions()}
```

**Step 2: Run existing tests**

Run: `cd server && uv run pytest tests/ -v`
Expected: All existing tests still pass.

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean.

**Step 3: Commit**

```bash
git add server/src/warren/app.py server/src/warren/bus.py
git commit -m "refactor: replace event_queues with SessionBus pub/sub"
```

---

### Task 3: Voice Protocol Module

Message types and builders for the OpenClaw voice protocol. Pure functions,
no I/O — easy to test.

**Files:**
- Create: `server/src/warren/voice_protocol.py`
- Create: `server/tests/test_voice_protocol.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_voice_protocol.py
"""Tests for OpenClaw voice protocol message builders/parsers."""

import json
import pytest
from warren.voice_protocol import (
    build_challenge,
    build_hello_ok,
    build_hello_error,
    build_chat_delta,
    build_chat_final,
    build_tick,
    parse_client_message,
)


def test_build_challenge():
    msg = build_challenge("abc123")
    assert msg["type"] == "connect.challenge"
    assert msg["nonce"] == "abc123"


def test_build_hello_ok():
    msg = build_hello_ok("device-1")
    assert msg["type"] == "hello-ok"
    assert msg["deviceId"] == "device-1"


def test_build_hello_error():
    msg = build_hello_error("bad token")
    assert msg["type"] == "hello-error"
    assert msg["reason"] == "bad token"


def test_build_chat_delta():
    msg = build_chat_delta("partial text")
    assert msg["type"] == "chat"
    assert msg["data"]["state"] == "delta"
    assert msg["data"]["text"] == "partial text"


def test_build_chat_final():
    msg = build_chat_final("full response")
    assert msg["type"] == "chat"
    assert msg["data"]["state"] == "final"
    assert msg["data"]["text"] == "full response"


def test_build_tick():
    msg = build_tick()
    assert msg["type"] == "tick"
    assert "timestamp" in msg


def test_parse_connect_message():
    raw = json.dumps({
        "type": "connect",
        "authToken": "tok123",
        "nonce": "abc",
        "protocol": "1.0",
    })
    parsed = parse_client_message(raw)
    assert parsed["type"] == "connect"
    assert parsed["authToken"] == "tok123"
    assert parsed["nonce"] == "abc"


def test_parse_chat_send():
    raw = json.dumps({
        "type": "chat.send",
        "data": {"message": "hello world"},
    })
    parsed = parse_client_message(raw)
    assert parsed["type"] == "chat.send"
    assert parsed["data"]["message"] == "hello world"


def test_parse_invalid_json():
    with pytest.raises(ValueError, match="Invalid message"):
        parse_client_message("not json {{{")


def test_parse_missing_type():
    with pytest.raises(ValueError, match="Missing 'type'"):
        parse_client_message(json.dumps({"data": "no type"}))
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_voice_protocol.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Implement the protocol module**

```python
# server/src/warren/voice_protocol.py
"""OpenClaw voice protocol message builders and parsers.

Implements the minimal subset of the OpenClaw WebSocket protocol needed
for R1 PTT voice input/output. Pure functions, no I/O.

Protocol flow:
  S→C: connect.challenge {nonce}
  C→S: connect {authToken, nonce, protocol}
  S→C: hello-ok {deviceId} | hello-error {reason}
  C→S: chat.send {data: {message}}
  S→C: chat {data: {state: "delta"|"final", text}}
  S→C: tick {timestamp}
"""

from __future__ import annotations

import json
import time


def build_challenge(nonce: str) -> dict:
    return {"type": "connect.challenge", "nonce": nonce}


def build_hello_ok(device_id: str) -> dict:
    return {"type": "hello-ok", "deviceId": device_id}


def build_hello_error(reason: str) -> dict:
    return {"type": "hello-error", "reason": reason}


def build_chat_delta(text: str) -> dict:
    return {"type": "chat", "data": {"state": "delta", "text": text}}


def build_chat_final(text: str) -> dict:
    return {"type": "chat", "data": {"state": "final", "text": text}}


def build_tick() -> dict:
    return {"type": "tick", "timestamp": int(time.time() * 1000)}


def parse_client_message(raw: str) -> dict:
    """Parse a client WebSocket message. Raises ValueError on bad input."""
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid message: {e}") from e
    if "type" not in msg:
        raise ValueError("Missing 'type' field in message")
    return msg
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_voice_protocol.py -v`
Expected: 10 passed

**Step 5: Commit**

```bash
git add server/src/warren/voice_protocol.py server/tests/test_voice_protocol.py
git commit -m "feat: add OpenClaw voice protocol message builders/parsers"
```

---

### Task 4: Voice WebSocket Handler

The core voice endpoint. Handles the OpenClaw handshake, routes `chat.send`
messages to sessions via the adapter, and streams responses back as `chat`
events for TTS.

**Files:**
- Create: `server/src/warren/voice.py`
- Create: `server/tests/test_voice.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_voice.py
"""Tests for voice WebSocket handler."""

import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient
from starlette.testclient import TestClient as StarletteTestClient

from warren.app import create_app
from warren.config import Settings


@pytest.fixture
def settings(tmp_path):
    db_path = str(tmp_path / "test.db")
    config_path = str(tmp_path / "config.yaml")
    (tmp_path / "config.yaml").write_text("repos: {}")
    return Settings(
        db=db_path,
        config=config_path,
        backend="direct",
        admin_token="admin123",
        voice_enabled=True,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    return TestClient(app)


def test_voice_disabled_rejects_connection(tmp_path):
    """When voice_enabled=False, WS connections are rejected."""
    db_path = str(tmp_path / "test.db")
    config_path = str(tmp_path / "config.yaml")
    (tmp_path / "config.yaml").write_text("repos: {}")
    s = Settings(
        db=db_path,
        config=config_path,
        backend="direct",
        admin_token="admin123",
        voice_enabled=False,
    )
    app = create_app(s)
    client = TestClient(app)
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/voice"):
            pass


def test_handshake_sends_challenge(client):
    """Server sends connect.challenge immediately on connection."""
    with client.websocket_connect("/ws/voice") as ws:
        msg = json.loads(ws.receive_text())
        assert msg["type"] == "connect.challenge"
        assert "nonce" in msg


def test_handshake_valid_token(client):
    """Valid device token completes handshake with hello-ok."""
    # Create a device token via the admin API
    resp = client.get("/pair", headers={"x-admin-token": "admin123"})
    pairing_token = resp.json()["pairing_token"]
    resp = client.post("/pair/confirm", json={
        "pairing_token": pairing_token,
        "device_name": "test-voice",
    })
    device_token = resp.json()["device_token"]

    with client.websocket_connect("/ws/voice") as ws:
        challenge = json.loads(ws.receive_text())
        nonce = challenge["nonce"]
        ws.send_text(json.dumps({
            "type": "connect",
            "authToken": device_token,
            "nonce": nonce,
            "protocol": "1.0",
        }))
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello-ok"


def test_handshake_invalid_token(client):
    """Invalid token gets hello-error and connection closes."""
    with client.websocket_connect("/ws/voice") as ws:
        challenge = json.loads(ws.receive_text())
        ws.send_text(json.dumps({
            "type": "connect",
            "authToken": "bad-token",
            "nonce": challenge["nonce"],
            "protocol": "1.0",
        }))
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello-error"
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_voice.py -v`
Expected: FAIL — voice_enabled not a valid Setting field / no /ws/voice route

**Step 3: Add `voice_enabled` to Settings**

In `server/src/warren/config.py`, add to `Settings`:

```python
voice_enabled: bool = False
```

**Step 4: Implement the voice handler**

```python
# server/src/warren/voice.py
"""Voice WebSocket handler — OpenClaw protocol for R1 PTT.

Handles the handshake, routes chat.send messages to the active session
via the adapter, and streams responses back as chat events for TTS.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets

from fastapi import WebSocket, WebSocketDisconnect

from warren.bus import SessionBus
from warren.db import Database
from warren.voice_protocol import (
    build_challenge,
    build_chat_delta,
    build_chat_final,
    build_hello_error,
    build_hello_ok,
    build_tick,
    parse_client_message,
)

logger = logging.getLogger(__name__)

# How often to send keepalive ticks (seconds)
TICK_INTERVAL = 15


async def voice_handler(
    ws: WebSocket,
    bus: SessionBus,
    db: Database,
    adapter,
    config,
    voice_enabled: bool,
) -> None:
    """Main voice WebSocket handler. Called from the app route."""
    if not voice_enabled:
        await ws.close(code=4003, reason="Voice disabled")
        return

    await ws.accept()

    # --- Handshake ---
    nonce = secrets.token_hex(16)
    await ws.send_text(json.dumps(build_challenge(nonce)))

    try:
        raw = await asyncio.wait_for(ws.receive_text(), timeout=10.0)
    except (asyncio.TimeoutError, WebSocketDisconnect):
        return

    try:
        msg = parse_client_message(raw)
    except ValueError:
        await ws.send_text(json.dumps(build_hello_error("invalid message")))
        await ws.close()
        return

    if msg.get("type") != "connect":
        await ws.send_text(json.dumps(build_hello_error("expected connect")))
        await ws.close()
        return

    token = msg.get("authToken", "")
    if not await db.validate_device_token(token):
        await ws.send_text(json.dumps(build_hello_error("invalid token")))
        await ws.close()
        return

    device_id = token[:8]
    await ws.send_text(json.dumps(build_hello_ok(device_id)))
    logger.info("Voice client authenticated: %s", device_id)

    # --- Connected session ---
    # Track the session this voice connection is bound to
    active_session_id: str | None = None
    event_queue: asyncio.Queue | None = None

    async def find_or_create_session(message: str) -> str:
        """Find the most recent active session or create one."""
        nonlocal active_session_id, event_queue

        # If already bound to a session, reuse it
        if active_session_id:
            session = await db.get_session(active_session_id)
            if session and session.get("status") != "terminated":
                return active_session_id

        # Find most recent non-terminated session
        sessions = await db.list_sessions()
        if sessions:
            active_session_id = sessions[0]["id"]
        else:
            # Create a new session with the first configured repo
            import uuid

            session_id = uuid.uuid4().hex
            repo_name = ""
            if config.repos:
                repo_name = next(iter(config.repos))
            await db.create_session(session_id, "voice session", repo_name)
            active_session_id = session_id

        # Subscribe to events for this session
        if event_queue:
            bus.unsubscribe(active_session_id, event_queue)
        event_queue = bus.subscribe(active_session_id)
        return active_session_id

    async def handle_chat_send(msg: dict) -> None:
        """Route a voice message to the active session."""
        data = msg.get("data", {})
        message = data.get("message", "")
        if not message:
            return

        session_id = await find_or_create_session(message)
        session = await db.get_session(session_id)

        repo_path = ""
        model = ""
        append_system_prompt = ""
        repo_name = session.get("repo", "") if session else ""

        if repo_name and repo_name in config.repos:
            repo_config = config.repos[repo_name]
            repo_path = repo_config.path
            model = repo_config.model
            append_system_prompt = repo_config.append_system_prompt

        await db.touch(session_id)
        await db.save_message(session_id, message)
        await db.update_status(session_id, "active")

        claude_sid = session.get("claude_session_id") if session else None

        from warren.adapters import BackendMessage

        await adapter.send(
            BackendMessage(
                kind="user_message" if claude_sid else "new_session",
                session_id=session_id,
                payload={
                    "message": message,
                    "repo_path": repo_path,
                    "resume_session_id": claude_sid,
                    "model": model,
                    "append_system_prompt": append_system_prompt,
                },
            )
        )

    async def tick_loop():
        """Send keepalive ticks."""
        try:
            while True:
                await asyncio.sleep(TICK_INTERVAL)
                await ws.send_text(json.dumps(build_tick()))
        except (WebSocketDisconnect, Exception):
            pass

    async def event_relay():
        """Relay session events to voice client as chat messages."""
        nonlocal event_queue
        accumulated_text = ""
        try:
            while True:
                if not event_queue:
                    await asyncio.sleep(0.1)
                    continue
                try:
                    event = await asyncio.wait_for(event_queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                event_type = event.get("type")
                if event_type == "text":
                    content = event.get("content", "")
                    if content:
                        accumulated_text += content
                        await ws.send_text(json.dumps(build_chat_delta(content)))
                elif event_type == "result":
                    summary = event.get("summary", accumulated_text)
                    await ws.send_text(json.dumps(build_chat_final(summary or accumulated_text)))
                    accumulated_text = ""
                # Skip tool and status events — not useful for TTS
        except (WebSocketDisconnect, Exception):
            pass

    # --- Main loop ---
    tick_task = asyncio.create_task(tick_loop())
    relay_task = asyncio.create_task(event_relay())

    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = parse_client_message(raw)
            except ValueError:
                continue

            if msg["type"] == "chat.send":
                await handle_chat_send(msg)
    except WebSocketDisconnect:
        logger.info("Voice client disconnected: %s", device_id)
    finally:
        tick_task.cancel()
        relay_task.cancel()
        if event_queue and active_session_id:
            bus.unsubscribe(active_session_id, event_queue)
```

**Step 5: Run tests**

Run: `cd server && uv run pytest tests/test_voice.py -v`
Expected: All pass (note: test_voice_disabled may need adjustment based on how
FastAPI handles WebSocket rejection — may raise a different exception type)

**Step 6: Run all tests + lint**

Run: `cd server && uv run pytest tests/ -v && uv run ruff check src/ tests/`
Expected: All pass, clean.

**Step 7: Commit**

```bash
git add server/src/warren/voice.py server/tests/test_voice.py server/src/warren/config.py
git commit -m "feat: add voice WebSocket handler with OpenClaw protocol"
```

---

### Task 5: Voice Pairing + Wire into app.py

Add the voice pairing QR endpoint and mount the voice WebSocket route.

**Files:**
- Modify: `server/src/warren/auth.py` — add `generate_voice_qr_png()`
- Modify: `server/src/warren/app.py` — add `/ws/voice` route + `/pair/voice/qr` endpoint

**Step 1: Add voice QR generator to auth.py**

```python
# Add to server/src/warren/auth.py

def generate_voice_qr_png(server_host: str, port: int, device_token: str) -> bytes:
    """Generate R1 voice gateway pairing QR code.

    Encodes connection info in the format the R1 expects for
    OpenClaw-compatible gateway pairing.
    """
    payload = json.dumps(
        {
            "type": "clawdbot-gateway",
            "version": 1,
            "ips": [server_host],
            "port": port,
            "token": device_token,
        }
    )
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
```

**Step 2: Add routes to app.py**

Add import:
```python
from fastapi import WebSocket
from warren.voice import voice_handler
from warren.auth import generate_voice_qr_png
```

Add WebSocket route (inside `create_app`, after the other routes):
```python
@app.websocket("/ws/voice")
async def voice_ws(websocket: WebSocket):
    await voice_handler(
        ws=websocket,
        bus=app.state.bus,
        db=app.state.db,
        adapter=app.state.adapter,
        config=app.state.config,
        voice_enabled=settings.voice_enabled,
    )
```

Add pairing endpoint (near the other `/pair` routes):
```python
@app.get("/pair/voice/qr", dependencies=[Depends(require_admin)])
async def pair_voice_qr(request: Request, db: Database = Depends(get_db)):
    """Generate QR code for R1 voice gateway pairing."""
    if not settings.voice_enabled:
        raise HTTPException(status_code=400, detail="Voice not enabled")
    device_token = secrets.token_hex(32)
    await db.store_device_token(device_token, "R1 Voice")
    server_host = request.base_url.hostname
    png = generate_voice_qr_png(server_host, settings.port, device_token)
    return Response(content=png, media_type="image/png")
```

**Step 3: Run all tests + lint**

Run: `cd server && uv run pytest tests/ -v && uv run ruff check src/ tests/`
Expected: All pass, clean.

**Step 4: Commit**

```bash
git add server/src/warren/auth.py server/src/warren/app.py
git commit -m "feat: add voice pairing QR + mount /ws/voice route"
```

---

### Task 6: Config + Docker

Add the `WARREN_VOICE_ENABLED` environment variable to docker-compose and
update CLAUDE.md.

**Files:**
- Modify: `docker-compose.yml`
- Modify: `CLAUDE.md`

**Step 1: Add env var to docker-compose.yml**

In the `warren` service `environment` section, add:
```yaml
- WARREN_VOICE_ENABLED=${WARREN_VOICE_ENABLED:-false}
```

**Step 2: Update CLAUDE.md**

Add to the SSE Event Types section or a new "Voice" section:
```markdown
## Voice Channel

Warren supports an optional WebSocket voice endpoint for R1 PTT interaction.
Enable with `WARREN_VOICE_ENABLED=true`. Speaks the OpenClaw protocol at
`/ws/voice`. Voice messages route to the same sessions as the Creation UI.

Pair via `GET /pair/voice/qr` (admin). The QR encodes gateway connection info
for the R1's native voice assistant pairing.
```

**Step 3: Commit**

```bash
git add docker-compose.yml CLAUDE.md
git commit -m "feat: add voice channel config and documentation"
```

---

### Task 7: Integration Test

WebSocket integration test using `websockets` library to verify the full
handshake and chat flow.

**Files:**
- Create: `server/tests/test_voice_integration.py`

**Step 1: Write integration test**

```python
# server/tests/test_voice_integration.py
"""Integration test for voice WebSocket — full handshake + chat flow."""

import asyncio
import json
import pytest
from fastapi.testclient import TestClient

from warren.app import create_app
from warren.config import Settings


@pytest.fixture
def settings(tmp_path):
    db_path = str(tmp_path / "test.db")
    config_path = str(tmp_path / "config.yaml")
    (tmp_path / "config.yaml").write_text("repos:\n  test:\n    path: /tmp/test")
    return Settings(
        db=db_path,
        config=config_path,
        backend="direct",
        admin_token="admin123",
        voice_enabled=True,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    return TestClient(app)


def _get_device_token(client) -> str:
    """Helper: create a device token via pairing flow."""
    resp = client.get("/pair", headers={"x-admin-token": "admin123"})
    pairing_token = resp.json()["pairing_token"]
    resp = client.post("/pair/confirm", json={
        "pairing_token": pairing_token,
        "device_name": "test-voice",
    })
    return resp.json()["device_token"]


def _do_handshake(ws, device_token: str) -> dict:
    """Helper: complete the OpenClaw handshake."""
    challenge = json.loads(ws.receive_text())
    assert challenge["type"] == "connect.challenge"
    ws.send_text(json.dumps({
        "type": "connect",
        "authToken": device_token,
        "nonce": challenge["nonce"],
        "protocol": "1.0",
    }))
    hello = json.loads(ws.receive_text())
    assert hello["type"] == "hello-ok"
    return hello


def test_full_handshake_flow(client):
    """Complete handshake: challenge → connect → hello-ok."""
    token = _get_device_token(client)
    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)


def test_chat_send_creates_session(client):
    """Sending chat.send when no sessions exist creates one."""
    token = _get_device_token(client)

    # Verify no sessions exist
    resp = client.get("/sessions", headers={"Authorization": f"Bearer {token}"})
    assert resp.json() == []

    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)
        ws.send_text(json.dumps({
            "type": "chat.send",
            "data": {"message": "hello from voice"},
        }))
        # Give the handler a moment to process
        # (In test, DirectAdapter may not produce output, but the session
        # should be created)

    # Session should now exist
    resp = client.get("/sessions", headers={"Authorization": f"Bearer {token}"})
    sessions = resp.json()
    assert len(sessions) >= 1


def test_voice_pairing_qr(client):
    """GET /pair/voice/qr returns a PNG image."""
    resp = client.get("/pair/voice/qr", headers={"x-admin-token": "admin123"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    # PNG magic bytes
    assert resp.content[:4] == b"\x89PNG"
```

**Step 2: Run integration tests**

Run: `cd server && uv run pytest tests/test_voice_integration.py -v`
Expected: All pass.

**Step 3: Run full test suite + lint**

Run: `cd server && uv run pytest tests/ -v && uv run ruff check src/ tests/`
Expected: All pass, clean.

**Step 4: Commit**

```bash
git add server/tests/test_voice_integration.py
git commit -m "test: add voice WebSocket integration tests"
```

---

## Verification Checklist

After all tasks:

1. `cd server && uv run ruff check src/ tests/` — lint clean
2. `cd server && uv run pytest tests/ -v` — all tests pass
3. `docker compose build warren` — builds clean
4. Deploy with `WARREN_VOICE_ENABLED=true`
5. `GET /pair/voice/qr` — generates QR PNG
6. Scan QR with R1 — confirms pairing
7. Press PTT on R1 — voice transcript appears in Warren session
8. Response plays back via R1 TTS
9. Same session visible in Creation browser
