# Code Reduction + R1 Test Harness Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Remove ~860 lines of dead code (DirectAdapter, unused JS, backend-switching logic) and add an E2E test harness that emulates the R1.

**Architecture:** Part 1 removes DirectAdapter/ClaudeRunner, dead JS files, and backend config switching. Part 2 adds pytest E2E tests using WebSocket client + Playwright against a docker-compose test stack with a mock Claude CLI.

**Tech Stack:** Python/FastAPI, pytest, websockets, Playwright, Docker Compose, bash

---

### Task 1: Delete DirectAdapter, ClaudeRunner, and their tests

**Files:**
- Delete: `server/src/warren/adapters/direct.py`
- Delete: `server/src/warren/claude_runner.py`
- Delete: `server/tests/test_claude_runner.py`
- Modify: `server/tests/test_adapters.py`

**Step 1: Delete the three files**

```bash
rm server/src/warren/adapters/direct.py
rm server/src/warren/claude_runner.py
rm server/tests/test_claude_runner.py
```

**Step 2: Remove TestDirectAdapter from test_adapters.py**

In `server/tests/test_adapters.py`, delete the entire `TestDirectAdapter` class (lines 37-159) and its imports. Keep only:
- `test_backend_message_defaults` (line 7)
- `test_backend_event_creation` (line 14)
- `test_backend_message_with_payload` (line 23)
- `TestNanoClawAdapter` class (line 162-237)

The remaining file should have these imports only:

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


class TestNanoClawAdapter:
    # ... keep all existing NanoClaw tests unchanged ...
```

Remove the `import asyncio` and `from unittest.mock import patch` imports (only used by TestDirectAdapter).

**Step 3: Run tests to verify nothing breaks**

```bash
cd server && uv run pytest tests/test_adapters.py -v
```

Expected: All NanoClaw adapter tests pass. No TestDirectAdapter tests (they were deleted).

**Step 4: Commit**

```bash
git add -A && git commit -m "refactor: remove DirectAdapter + ClaudeRunner (nanoclaw-only)"
```

---

### Task 2: Update test fixtures from DirectAdapter to NanoClawAdapter

Six test files create a `DirectAdapter` in their fixtures but only use it as a mock target (they patch `adapter.send`). Switch them to `NanoClawAdapter`.

**Files:**
- Modify: `server/tests/test_app.py`
- Modify: `server/tests/test_streaming.py`
- Modify: `server/tests/test_integration.py`
- Modify: `server/tests/test_voice.py`
- Modify: `server/tests/test_voice_integration.py`
- Modify: `server/tests/test_voice_pairing.py`

**Step 1: Update each fixture**

In each file, apply these changes:

**Import change:**
```python
# BEFORE:
from warren.adapters.direct import DirectAdapter

# AFTER:
from warren.adapters.nanoclaw import NanoClawAdapter
```

**Constructor change:**
```python
# BEFORE:
adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)

# AFTER:
adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
```

**Settings change** (where `backend="direct"` is set):
```python
# BEFORE:
backend="direct",

# AFTER:
# Delete this line entirely — 'backend' setting will be removed in Task 4
```

Here are the exact changes per file:

**`test_app.py` (lines 15-16, 53-55):**
- Line 15: `from warren.adapters.direct import DirectAdapter` → `from warren.adapters.nanoclaw import NanoClawAdapter`
- Line 53: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`

**`test_streaming.py` (lines 13-14, 37-38):**
- Line 13: `from warren.adapters.direct import DirectAdapter` → `from warren.adapters.nanoclaw import NanoClawAdapter`
- Line 37: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`

**`test_integration.py` (lines 16-17, 40-41):**
- Line 16: `from warren.adapters.direct import DirectAdapter` → `from warren.adapters.nanoclaw import NanoClawAdapter`
- Line 40: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`

**`test_voice.py` (lines 9, 25-26, 43-44, 64-65, 81-82):**
- Line 9: `from warren.adapters.direct import DirectAdapter` → `from warren.adapters.nanoclaw import NanoClawAdapter`
- Line 25-26: Remove `backend="direct",`
- Line 43-44: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`
- Line 64-65: Remove `backend="direct",`
- Line 81-82: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`

**`test_voice_integration.py` (lines 12, 30, 49-50):**
- Line 12: `from warren.adapters.direct import DirectAdapter` → `from warren.adapters.nanoclaw import NanoClawAdapter`
- Line 30: Remove `backend="direct",`
- Line 49: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`

**`test_voice_pairing.py` (lines 8, 22, 33-34):**
- Line 8: `from warren.adapters.direct import DirectAdapter` → `from warren.adapters.nanoclaw import NanoClawAdapter`
- Line 22: Remove `backend="direct",`
- Line 33: `adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)` → `adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))`

**Step 2: Run full test suite**

```bash
cd server && uv run pytest tests/ -v
```

Expected: All tests pass. No remaining imports of `DirectAdapter` or `ClaudeRunner`.

**Step 3: Verify no remaining references**

```bash
cd server && grep -r "DirectAdapter\|claude_runner\|ClaudeRunner" src/ tests/
```

Expected: No output.

**Step 4: Commit**

```bash
git add -A && git commit -m "refactor: switch test fixtures from DirectAdapter to NanoClawAdapter"
```

---

### Task 3: Remove dead Creation JS files

**Files:**
- Delete: `creation/js/probe.js`
- Delete: `creation/js/hardware.js`
- Modify: `creation/index.html`
- Modify: `creation/js/app.js`

**Step 1: Delete the JS files**

```bash
rm creation/js/probe.js
rm creation/js/hardware.js
```

**Step 2: Remove script tags from index.html**

In `creation/index.html`, delete these two lines:

```html
  <script src="js/hardware.js?v=20"></script>
```

```html
  <script src="js/probe.js?v=20"></script>
```

The scripts section should become:

```html
  <script src="js/api.js?v=20"></script>
  <script src="js/notify.js?v=20"></script>
  <script src="js/app.js?v=20"></script>
```

**Step 3: Remove Probe attachment from app.js**

In `creation/js/app.js`, delete lines 999-1003:

```javascript
  // Attach API probe (triple-tap "WARREN://" title to activate)
  if (typeof Probe !== "undefined") {
    const probeTarget = document.querySelector("#view-sessions .title");
    if (probeTarget) Probe.attach(probeTarget, sessionList);
  }
```

**Step 4: Remove Hardware references from app.js**

In `creation/js/app.js`, the `Hardware.bind(...)` calls (lines 833-959) reference the deleted `Hardware` global. Since `hardware.js` defined the `Hardware` object, these calls will throw `ReferenceError`.

However — looking more carefully, `Hardware.bind` is used for scroll wheel, side button, and long-press PTT. These are still valuable for the R1 physical buttons. The `hardware.js` file defines the Hardware object that translates raw DOM events (wheel, pointerdown, etc.) into named actions.

**Actually — re-read hardware.js before deleting.** Let me check what it does:

The `Hardware` object maps:
- `scrollUp` / `scrollDown` — scroll wheel events → navigate session list, palette, chat
- `sideClick` — R1 side button → select session, send message, etc.
- `longPressStart` / `longPressEnd` — long-press side button → STT recording

**The scroll wheel and side button bindings are actively used on the R1.** Only the STT (longPress) part is dead code.

**Revised plan:** Keep `hardware.js`. Only delete `probe.js`.

Updated step 1:
```bash
rm creation/js/probe.js
```

Updated step 2 — only remove probe.js script tag from index.html:
```html
<!-- DELETE THIS LINE: -->
  <script src="js/probe.js?v=20"></script>
```

Step 3 stays the same (remove Probe attachment from app.js).

Step 4 is no longer needed — hardware.js stays.

**Step 5: Verify the creation page loads**

Open `creation/index.html` in a browser or check no JS errors:
```bash
cd server && uv run python -c "
from pathlib import Path
html = Path('../creation/index.html').read_text()
assert 'probe.js' not in html
assert 'hardware.js' in html
print('OK: probe.js removed, hardware.js kept')
"
```

**Step 6: Commit**

```bash
git add -A && git commit -m "refactor: remove dead probe.js from Creation UI"
```

---

### Task 4: Clean up backend config and switching logic

**Files:**
- Modify: `server/src/warren/config.py`
- Modify: `server/src/warren/app.py`
- Modify: `creation/js/api.js`
- Modify: `creation/js/app.js`

**Step 1: Remove `backend` and `claude_bin` from Settings**

In `server/src/warren/config.py`, delete these two lines from the `Settings` class:

```python
    claude_bin: str = "claude"
    backend: str = "direct"
```

The Settings class should have these fields remaining:
```python
class Settings(BaseSettings):
    model_config = {"env_prefix": "WARREN_"}

    host: str = "0.0.0.0"
    port: int = 4030
    db: str = "warren.db"
    config: str = "config.yaml"
    anthropic_api_key: str = ""
    admin_token: str = ""
    data_dir: str = "data"
    nanoclaw_db: str = ""
    nanoclaw_ipc_dir: str = ""
    voice_enabled: bool = False
    voice_port: int = 443
    internal_secret: str = ""
```

**Step 2: Simplify `create_adapter()` in app.py**

Replace the entire `create_adapter` function (lines 72-85) with:

```python
def create_adapter(settings: Settings, config):
    """Create the NanoClaw backend adapter."""
    from warren.adapters.nanoclaw import NanoClawAdapter

    db_path, ipc_dir = _nanoclaw_paths(settings, config)
    return NanoClawAdapter(ipc_dir=ipc_dir, db_path=db_path)
```

Also remove the DirectAdapter import at the top of app.py (line 21):
```python
from warren.adapters.direct import DirectAdapter
```

**Step 3: Remove `/backend` endpoint from app.py**

Delete the `/backend` endpoint (lines 314-316):

```python
    @app.get("/backend")
    async def get_backend(request: Request, _token: str = Depends(require_auth)):
        return {"backend": request.app.state.settings.backend}
```

**Step 4: Remove `backend != "nanoclaw"` guards in app.py**

In `create_session` (around line 480), delete this line:
```python
        elif repo_name and settings.backend != "nanoclaw":
            raise HTTPException(status_code=404, detail=f"Unknown repo: {repo_name}")
```

In `monitor_health` (around line 637), simplify to always check nanoclaw:
```python
    @app.get("/monitor/health")
    async def monitor_health(
        request: Request,
        _token: str = Depends(require_auth),
    ):
        import os

        settings = request.app.state.settings
        result = {"warren": {"status": "ok"}}

        db_path, _ = _nanoclaw_paths(settings, request.app.state.config)
        if os.path.exists(db_path):
            result["nanoclaw"] = {"status": "ok"}
        else:
            result["nanoclaw"] = {
                "status": "unavailable",
                "detail": "DB not found",
            }

        return result
```

In `monitor_tasks` (around line 664), remove the `backend != "nanoclaw"` guard:
```python
    @app.get("/monitor/tasks")
    async def monitor_tasks(
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        db_path, _ = _nanoclaw_paths(settings, request.app.state.config)
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(db_path)
        tasks = await reader.list_tasks()
        return {"tasks": tasks}
```

In `pause_task` (around line 680), remove the guard:
```python
    @app.post("/monitor/tasks/{task_id}/pause")
    async def pause_task(
        task_id: str,
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        _, ipc_dir = _nanoclaw_paths(settings, request.app.state.config)
        from warren.ipc import write_ipc_task

        write_ipc_task(
            ipc_dir=ipc_dir,
            group="warren",
            task_id=f"pause-{task_id}",
            payload={
                "type": "pause_task",
                "task_id": task_id,
                "owner_group": "warren",
            },
        )
        return {"status": "paused", "task_id": task_id}
```

Same for `resume_task` — remove the guard.

**Step 5: Remove `fetchBackend` from api.js**

In `creation/js/api.js`, delete the function (lines 49-51):
```javascript
  async function fetchBackend() {
    return _fetch("/backend");
  }
```

And remove `fetchBackend` from the return object (line 153):
```javascript
    fetchBackend,
```

**Step 6: Remove `backendType` from app.js**

In `creation/js/app.js`, make these changes:

1. Delete line 13: `let backendType = "direct";`

2. Replace the `initialize` function (lines 1005-1027) — remove the fetchBackend call:
```javascript
  async function initialize() {
    const result = Warren.initFromUrl();
    if (result.ok) {
      showView("sessions");
      return;
    }
    sessionList.textContent = "";
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "ERR: " + result.reason;
    sessionList.appendChild(empty);

    const debug = document.createElement("div");
    debug.className = "empty-state";
    debug.style.fontSize = "10px";
    debug.style.wordBreak = "break-all";
    debug.textContent = window.location.href;
    sessionList.appendChild(debug);
  }
```

3. In `createSessionFromPalette` (around line 690), replace the workflow branch that checks backendType:

```javascript
    // BEFORE (lines 699-711):
    } else {
        try {
          let repoName = "";
          if (backendType !== "nanoclaw") {
            const repos = await Warren.fetchRepos();
            repoName = Object.keys(repos)[0];
            if (!repoName) { appendRawMsg("msg-error", "No repos configured"); return; }
          }
          const prompt = composeWorkflowPrompt(item.steps);
          const data = await Warren.createSession(repoName, prompt);
          openSession({ id: data.session_id, name: data.name, repo: data.repo });
        } catch (err) {
          appendRawMsg("msg-error", "Failed to create session");
        }
    }

    // AFTER:
    } else {
        try {
          const prompt = composeWorkflowPrompt(item.steps);
          const data = await Warren.createSession("", prompt);
          openSession({ id: data.session_id, name: data.name, repo: data.repo });
        } catch (err) {
          appendRawMsg("msg-error", "Failed to create session");
        }
    }
```

4. Same pattern for the action/recent branch (around lines 728-742):
```javascript
    // BEFORE:
    try {
      let repoName = "";
      if (backendType !== "nanoclaw") {
        const repos = await Warren.fetchRepos();
        repoName = Object.keys(repos)[0];
        if (!repoName) {
          appendRawMsg("msg-error", "No repos configured");
          return;
        }
      }
      const data = await Warren.createSession(repoName, item.prompt);

    // AFTER:
    try {
      const data = await Warren.createSession("", item.prompt);
```

5. Simplify `loadRepos` (around line 772) — always hide repo picker:
```javascript
  async function loadRepos() {
    const repoLabel = repoSelect.previousElementSibling;
    repoSelect.style.display = "none";
    if (repoLabel) repoLabel.style.display = "none";
    initialMsg.focus();
  }
```

6. In `startSession` (around line 811), remove the backendType guard:
```javascript
    // BEFORE:
    if (!repo && backendType !== "nanoclaw") return;

    // AFTER:
    // (delete this line entirely — repo is always optional with nanoclaw)
```

7. In `handleEvent` case `"tool"` (around lines 313-329), remove the DirectAdapter branch:
```javascript
      case "tool": {
        flushToolBuffer();
        const label = event.tool
          ? event.tool + " " + (event.summary || "")
          : event.action || "tool";
        appendRawMsg("msg-tool", label);
        break;
      }
```

**Step 7: Run lint and tests**

```bash
cd server && uv run ruff check src/ tests/
cd server && uv run pytest tests/ -v
```

Expected: Lint clean, all tests pass.

**Step 8: Verify no remaining references to removed code**

```bash
grep -r "backendType\|fetchBackend\|backend.*direct\|DirectAdapter\|claude_runner\|ClaudeRunner\|claude_bin" server/src/ server/tests/ creation/
```

Expected: No output (except possibly CLAUDE.md docs, which is fine).

**Step 9: Commit**

```bash
git add -A && git commit -m "refactor: remove backend switching logic (nanoclaw-only)"
```

---

### Task 5: Update tests for removed /backend endpoint and Settings fields

**Files:**
- Modify: `server/tests/test_app.py` (if it tests `/backend`)
- Modify: `server/tests/test_monitor.py` (monitor tests may assume direct backend)
- Modify: `server/tests/test_config.py` (if it tests `backend` or `claude_bin` fields)

**Step 1: Check and fix test_config.py**

Search for tests that reference `backend` or `claude_bin` in Settings and remove/update them.

```bash
cd server && grep -n "backend\|claude_bin" tests/test_config.py
```

Remove any tests that assert on `settings.backend` or `settings.claude_bin`.

**Step 2: Check and fix test_monitor.py**

The `monitor_app` fixture (line 19) doesn't set `backend`, so it defaults. Since we removed the `backend` field, the default is now always nanoclaw. The test `test_returns_empty_when_no_nanoclaw` (line 100) may need updating — it currently expects `{"tasks": []}` when `backend != "nanoclaw"`, but now monitor_tasks always tries to read the NanoClaw DB. If the DB doesn't exist, it should still return empty or handle gracefully.

Check the monitor fixture uses the lifespan (which calls `create_adapter`), so it will now try to create a NanoClawAdapter. The fixture already has `tmp_path`, so the IPC dir will be created under tmp_path. But the NanoClaw DB won't exist, so `monitor_tasks` will try to read a non-existent file.

Fix: ensure `NanoClawDbReader.list_tasks()` handles missing DB gracefully, OR update the test to expect the actual behavior.

**Step 3: Run full test suite**

```bash
cd server && uv run pytest tests/ -v
```

Fix any failures.

**Step 4: Commit**

```bash
git add -A && git commit -m "test: update tests for nanoclaw-only backend"
```

---

### Task 6: Create mock Claude CLI

**Files:**
- Create: `tests/e2e/mock-claude`

**Step 1: Write the mock claude script**

Create `tests/e2e/mock-claude` — a shell script that mimics `claude -p "..." --output-format stream-json`:

```bash
#!/bin/bash
# Mock Claude CLI for E2E testing.
# Reads -p argument and returns canned stream-json output.

MESSAGE=""
while [[ $# -gt 0 ]]; do
  case $1 in
    -p) MESSAGE="$2"; shift 2 ;;
    *) shift ;;
  esac
done

# Simulate short processing delay
sleep 0.5

# Emit stream-json lines matching real Claude CLI output format
echo '{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"I received your message: '"${MESSAGE}"'"}]}}'
sleep 0.2
echo '{"type":"result","result":"Mock response complete.","session_id":"mock-session-001"}'
```

**Step 2: Make it executable**

```bash
chmod +x tests/e2e/mock-claude
```

**Step 3: Test it locally**

```bash
./tests/e2e/mock-claude -p "hello world" --output-format stream-json
```

Expected output:
```
{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"I received your message: hello world"}]}}
{"type":"result","result":"Mock response complete.","session_id":"mock-session-001"}
```

**Step 4: Commit**

```bash
git add tests/e2e/mock-claude && git commit -m "test: add mock Claude CLI for E2E testing"
```

---

### Task 7: Create docker-compose test override

**Files:**
- Create: `tests/e2e/docker-compose.test.yml`

**Step 1: Write the test compose override**

This overlays the base `docker-compose.yml` to:
- Mount mock-claude into the NanoClaw agent container image build
- Set test secrets
- Expose Warren on a fixed test port

```yaml
# tests/e2e/docker-compose.test.yml
# Override for E2E testing — uses mock Claude CLI, no real API key needed.
# Usage: docker compose -f docker-compose.yml -f tests/e2e/docker-compose.test.yml up -d

services:
  warren:
    environment:
      - ANTHROPIC_API_KEY=sk-test-mock
      - WARREN_ADMIN_TOKEN=test-admin-token
      - WARREN_INTERNAL_SECRET=test-internal-secret
      - WARREN_VOICE_ENABLED=true
      - WARREN_VOICE_PORT=443
    ports:
      - "14030:4030"

  nanoclaw:
    environment:
      - ANTHROPIC_API_KEY=sk-test-mock
      - WARREN_INTERNAL_SECRET=test-internal-secret
    volumes:
      - ./tests/e2e/mock-claude:/usr/local/bin/claude:ro
```

**Step 2: Commit**

```bash
git add tests/e2e/docker-compose.test.yml && git commit -m "test: add docker-compose test override for E2E"
```

---

### Task 8: Create E2E test conftest with docker-compose lifecycle

**Files:**
- Create: `tests/e2e/__init__.py`
- Create: `tests/e2e/conftest.py`

**Step 1: Write conftest.py**

```python
"""E2E test fixtures — manages docker-compose lifecycle."""

import os
import secrets
import subprocess
import time

import httpx
import pytest

WARREN_URL = os.environ.get("WARREN_E2E_URL", "http://localhost:14030")
COMPOSE_FILES = [
    "docker-compose.yml",
    "tests/e2e/docker-compose.test.yml",
]
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _compose_cmd(*args: str) -> list[str]:
    """Build a docker compose command with the right -f flags."""
    cmd = ["docker", "compose"]
    for f in COMPOSE_FILES:
        cmd.extend(["-f", os.path.join(PROJECT_ROOT, f)])
    cmd.extend(args)
    return cmd


@pytest.fixture(scope="session")
def compose_stack():
    """Start docker-compose stack for the test session, tear down after."""
    # Build and start
    subprocess.run(_compose_cmd("build"), check=True, cwd=PROJECT_ROOT)
    subprocess.run(
        _compose_cmd("up", "-d", "--wait"),
        check=True,
        cwd=PROJECT_ROOT,
    )

    # Wait for Warren health endpoint
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{WARREN_URL}/health", timeout=2)
            if resp.status_code == 200:
                break
        except httpx.ConnectError:
            pass
        time.sleep(1)
    else:
        # Dump logs on failure
        subprocess.run(_compose_cmd("logs"), cwd=PROJECT_ROOT)
        pytest.fail("Warren did not become healthy within 60 seconds")

    yield WARREN_URL

    # Tear down
    subprocess.run(_compose_cmd("down", "-v"), cwd=PROJECT_ROOT)


@pytest.fixture
def warren_url(compose_stack) -> str:
    """Return the Warren base URL."""
    return compose_stack


@pytest.fixture
def admin_headers() -> dict:
    """Admin auth headers for test endpoints."""
    return {"X-Admin-Token": "test-admin-token"}


@pytest.fixture
def device_token(warren_url, admin_headers) -> str:
    """Create a device token via pairing flow."""
    resp = httpx.get(f"{warren_url}/pair", headers=admin_headers)
    assert resp.status_code == 200
    pairing_token = resp.json()["pairing_token"]

    resp = httpx.post(
        f"{warren_url}/pair/confirm",
        json={"pairing_token": pairing_token, "device_name": "e2e-test"},
    )
    assert resp.status_code == 200
    return resp.json()["device_token"]


@pytest.fixture
def auth_headers(device_token) -> dict:
    """Device auth headers."""
    return {"Authorization": f"Bearer {device_token}"}
```

Also create the empty `__init__.py`:

```python
```

**Step 2: Commit**

```bash
git add tests/e2e/ && git commit -m "test: add E2E conftest with docker-compose lifecycle"
```

---

### Task 9: Create voice PTT E2E tests

**Files:**
- Create: `tests/e2e/test_voice_e2e.py`

**Step 1: Write voice E2E tests**

```python
"""E2E tests for R1 voice PTT interface (OpenClaw WebSocket protocol)."""

import json

import pytest
import websockets.sync.client as ws_client


def _ws_url(warren_url: str) -> str:
    """Convert http://host:port to ws://host:port/."""
    return warren_url.replace("http://", "ws://") + "/"


class TestVoiceHandshake:
    def test_challenge_on_connect(self, warren_url):
        """Server sends connect.challenge immediately after WebSocket open."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            msg = json.loads(ws.recv(timeout=5))
            assert msg["type"] == "event"
            assert msg["event"] == "connect.challenge"
            assert "nonce" in msg["payload"]

    def test_full_handshake(self, warren_url, device_token):
        """Challenge -> connect -> hello-ok with valid token."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            challenge = json.loads(ws.recv(timeout=5))
            nonce = challenge["payload"]["nonce"]

            ws.send(json.dumps({
                "type": "req",
                "id": "connect-1",
                "method": "connect",
                "params": {
                    "minProtocol": 3,
                    "maxProtocol": 3,
                    "auth": {"token": device_token},
                    "client": {"id": "e2e-test", "version": "1.0", "platform": "test"},
                    "role": "node",
                    "device": {"id": "e2e-device", "nonce": nonce},
                },
            }))

            hello = json.loads(ws.recv(timeout=5))
            assert hello["type"] == "res"
            assert hello["ok"] is True
            assert hello["payload"]["type"] == "hello-ok"

    def test_invalid_token_rejected(self, warren_url):
        """Connect with bad token returns hello-error."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            challenge = json.loads(ws.recv(timeout=5))
            nonce = challenge["payload"]["nonce"]

            ws.send(json.dumps({
                "type": "req",
                "id": "connect-1",
                "method": "connect",
                "params": {
                    "minProtocol": 3,
                    "maxProtocol": 3,
                    "auth": {"token": "bad-token"},
                    "client": {"id": "e2e-test", "version": "1.0", "platform": "test"},
                    "role": "node",
                    "device": {"id": "e2e-device", "nonce": nonce},
                },
            }))

            hello = json.loads(ws.recv(timeout=5))
            assert hello["type"] == "res"
            assert hello["ok"] is False


class TestVoiceChatSend:
    def _handshake(self, ws, device_token: str) -> None:
        """Helper: complete handshake."""
        challenge = json.loads(ws.recv(timeout=5))
        nonce = challenge["payload"]["nonce"]
        ws.send(json.dumps({
            "type": "req",
            "id": "connect-1",
            "method": "connect",
            "params": {
                "minProtocol": 3,
                "maxProtocol": 3,
                "auth": {"token": device_token},
                "client": {"id": "e2e-test", "version": "1.0", "platform": "test"},
                "role": "node",
                "device": {"id": "e2e-device", "nonce": "test"},
            },
        }))
        hello = json.loads(ws.recv(timeout=5))
        assert hello["ok"] is True

    def test_chat_send_gets_ack(self, warren_url, device_token):
        """Sending chat.send returns a chat-ack response."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            self._handshake(ws, device_token)

            ws.send(json.dumps({
                "type": "req",
                "id": "chat-1",
                "method": "chat.send",
                "params": {
                    "sessionKey": "main",
                    "message": "E2E test message",
                    "idempotencyKey": "e2e-idem-1",
                },
            }))

            ack = json.loads(ws.recv(timeout=10))
            assert ack["type"] == "res"
            assert ack["ok"] is True
            assert ack["id"] == "chat-1"
```

**Step 2: Commit**

```bash
git add tests/e2e/test_voice_e2e.py && git commit -m "test: add voice PTT E2E tests"
```

---

### Task 10: Create Creation UI E2E tests with Playwright

**Files:**
- Create: `tests/e2e/test_creation_e2e.py`

**Step 1: Install Playwright test dependency**

```bash
pip install playwright pytest-playwright
playwright install chromium
```

**Step 2: Write Creation E2E tests**

```python
"""E2E tests for R1 Creation UI at 240x282 viewport."""

import re

import pytest
from playwright.sync_api import Page, expect


@pytest.fixture
def r1_page(page: Page, warren_url, device_token) -> Page:
    """Navigate to Creation UI at R1 viewport size."""
    page.set_viewport_size({"width": 240, "height": 282})
    page.goto(f"{warren_url}/creation/?token={device_token}")
    return page


class TestCreationLoads:
    def test_session_list_renders(self, r1_page):
        """Creation UI loads and shows session list or empty state."""
        expect(r1_page.locator("#view-sessions")).to_be_visible()
        # Either sessions or "NO SESSIONS" text
        r1_page.wait_for_selector("#session-list", timeout=5000)

    def test_connection_dot_green(self, r1_page):
        """Connection indicator turns green when server is reachable."""
        dot = r1_page.locator("#connection-dot")
        expect(dot).to_have_class(re.compile(r"dot-green"))

    def test_viewport_is_240x282(self, r1_page):
        """Verify viewport matches R1 dimensions."""
        size = r1_page.viewport_size
        assert size["width"] == 240
        assert size["height"] == 282


class TestMonitorView:
    def test_monitor_loads(self, r1_page):
        """Clicking MON button shows the monitor view."""
        r1_page.click("#btn-monitor")
        expect(r1_page.locator("#view-monitor")).to_have_class(re.compile(r"active"))
        expect(r1_page.locator("#monitor-health")).to_be_visible()

    def test_monitor_shows_health(self, r1_page):
        """Monitor view shows health status after refresh."""
        r1_page.click("#btn-monitor")
        r1_page.click("#btn-monitor-refresh")
        r1_page.wait_for_timeout(1000)
        # Should show warren health status
        health = r1_page.locator("#monitor-health")
        expect(health).to_contain_text("warren")
```

**Step 3: Commit**

```bash
git add tests/e2e/test_creation_e2e.py && git commit -m "test: add Creation UI E2E tests with Playwright"
```

---

### Task 11: Create full pipeline E2E test

**Files:**
- Create: `tests/e2e/test_pipeline_e2e.py`

**Step 1: Write pipeline E2E test**

This test verifies the full round-trip: voice message → NanoClaw → mock agent → callback → Warren → SSE/WebSocket.

```python
"""E2E test for full NanoClaw pipeline: voice → agent → callback → response."""

import json
import threading
import time

import httpx
import websockets.sync.client as ws_client


def _ws_url(warren_url: str) -> str:
    return warren_url.replace("http://", "ws://") + "/"


def _handshake(ws, device_token: str) -> None:
    """Complete OpenClaw handshake."""
    challenge = json.loads(ws.recv(timeout=5))
    nonce = challenge["payload"]["nonce"]
    ws.send(json.dumps({
        "type": "req",
        "id": "connect-1",
        "method": "connect",
        "params": {
            "minProtocol": 3,
            "maxProtocol": 3,
            "auth": {"token": device_token},
            "client": {"id": "e2e-test", "version": "1.0", "platform": "test"},
            "role": "node",
            "device": {"id": "e2e-device", "nonce": nonce},
        },
    }))
    hello = json.loads(ws.recv(timeout=5))
    assert hello["ok"] is True


class TestFullPipeline:
    def test_voice_message_round_trip(self, warren_url, device_token, auth_headers):
        """Voice chat.send → NanoClaw processes → response arrives via WebSocket."""
        with ws_client.connect(_ws_url(warren_url), close_timeout=5) as ws:
            _handshake(ws, device_token)

            # Send a message via voice
            ws.send(json.dumps({
                "type": "req",
                "id": "chat-1",
                "method": "chat.send",
                "params": {
                    "sessionKey": "main",
                    "message": "Full pipeline test",
                    "idempotencyKey": "pipeline-1",
                },
            }))

            # Collect events (ack + chat events) with timeout
            events = []
            deadline = time.time() + 120  # 2 min for agent to complete
            got_final = False

            while time.time() < deadline and not got_final:
                try:
                    raw = ws.recv(timeout=10)
                    msg = json.loads(raw)
                    events.append(msg)

                    # Check for final chat event
                    if (
                        msg.get("type") == "event"
                        and msg.get("event") == "chat"
                        and msg.get("payload", {}).get("state") == "final"
                    ):
                        got_final = True
                except TimeoutError:
                    continue

            # Verify we got an ack
            acks = [e for e in events if e.get("type") == "res" and e.get("id") == "chat-1"]
            assert len(acks) == 1, f"Expected 1 ack, got {len(acks)}: {acks}"

            # Verify we got at least one chat event
            chat_events = [e for e in events if e.get("event") == "chat"]
            assert len(chat_events) >= 1, f"Expected chat events, got: {events}"

            # Verify final event has content
            if got_final:
                final = [e for e in chat_events if e["payload"].get("state") == "final"]
                assert len(final) == 1
                content = final[0]["payload"]["message"]
                assert isinstance(content, dict)

    def test_voice_message_visible_in_session_list(
        self, warren_url, device_token, auth_headers,
    ):
        """After voice chat.send, session appears in HTTP session list."""
        with ws_client.connect(_ws_url(warren_url), close_timeout=5) as ws:
            _handshake(ws, device_token)

            ws.send(json.dumps({
                "type": "req",
                "id": "chat-1",
                "method": "chat.send",
                "params": {
                    "sessionKey": "main",
                    "message": "Session visibility test",
                    "idempotencyKey": "visibility-1",
                },
            }))

            # Wait a moment for session creation
            time.sleep(2)

        # Check via HTTP API
        resp = httpx.get(f"{warren_url}/sessions", headers=auth_headers)
        assert resp.status_code == 200
        sessions = resp.json()
        assert len(sessions) >= 1
```

**Step 2: Commit**

```bash
git add tests/e2e/test_pipeline_e2e.py && git commit -m "test: add full pipeline E2E test"
```

---

### Task 12: Run full verification

**Step 1: Lint**

```bash
cd server && uv run ruff check src/ tests/
```

Expected: Clean.

**Step 2: Unit tests**

```bash
cd server && uv run pytest tests/ -v --ignore=tests/e2e
```

Expected: All pass.

**Step 3: Verify no dead references**

```bash
grep -r "DirectAdapter\|ClaudeRunner\|claude_runner\|claude_bin\|fetchBackend\|backendType\|probe\.js" server/src/ server/tests/ creation/ --include="*.py" --include="*.js" --include="*.html" --include="*.ts"
```

Expected: No output (except CLAUDE.md or design docs).

**Step 4: E2E tests (if docker available)**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren && docker compose -f docker-compose.yml -f tests/e2e/docker-compose.test.yml up -d --build --wait
cd server && uv run pytest tests/e2e/ -v
docker compose -f docker-compose.yml -f tests/e2e/docker-compose.test.yml down -v
```

**Step 5: Final commit and push**

```bash
git add -A && git commit -m "chore: final cleanup and verification"
git push
```
