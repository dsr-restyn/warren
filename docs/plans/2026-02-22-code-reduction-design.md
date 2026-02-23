# Code Reduction + R1 Test Harness Design

## Context

Now that PTT voice is the primary interaction method and NanoClaw is the only
production backend, Warren carries ~860 lines of dead code: the DirectAdapter
subprocess system, unused Creation JS modules, and backend-switching logic.

Additionally, there's no way to test the full R1 pipeline without a physical
device. An E2E test harness that emulates both R1 interfaces (voice PTT and
Creation WebView) against a local docker-compose stack would catch regressions
automatically.

## Part 1: Surgical Code Removal

### 1A. Remove DirectAdapter + ClaudeRunner

**Delete entirely:**
- `server/src/warren/adapters/direct.py` (118 lines)
- `server/src/warren/claude_runner.py` (148 lines)
- `server/tests/test_claude_runner.py` (119 lines)

**Modify `server/tests/test_adapters.py`:**
- Delete `TestDirectAdapter` class (lines 37-159)
- Keep `TestNanoClawAdapter` and message/event unit tests

**Simplify `server/src/warren/app.py`:**
- Remove `from warren.adapters.direct import DirectAdapter` import
- Simplify `create_adapter()` to always create NanoClawAdapter (no switch)
- Remove `backend != "nanoclaw"` special case in `create_session` (line 480-481)

**Fix test fixtures** in 6 files that use DirectAdapter as a mock target:
- `test_app.py`, `test_streaming.py`, `test_integration.py`
- `test_voice.py`, `test_voice_integration.py`, `test_voice_pairing.py`
- Replace `DirectAdapter(...)` with `NanoClawAdapter(ipc_dir=...)` in fixtures

### 1B. Remove Dead Creation JS

**Delete entirely:**
- `creation/js/probe.js` (234 lines) -- network diagnostics, triple-tap activated
- `creation/js/hardware.js` (45 lines) -- unimplemented R1 STT button mapping

**Modify `creation/index.html`:**
- Remove `<script>` tags for probe.js and hardware.js

**Modify `creation/js/app.js`:**
- Remove Probe attachment code (lines 999-1002)

### 1C. Clean Up Backend Config

**Modify `server/src/warren/config.py`:**
- Remove `Settings.backend` field (always nanoclaw)
- Remove `Settings.claude_bin` field (only used by DirectAdapter)

**Modify `server/src/warren/app.py`:**
- `create_adapter()` always creates NanoClawAdapter, no switch statement
- Remove `/backend` endpoint (line 314-316)
- Remove `backend != "nanoclaw"` guards in monitor endpoints

**Modify `creation/js/api.js`:**
- Remove `Warren.fetchBackend()` function

**Modify `creation/js/app.js`:**
- Remove `backendType` variable and all branches that check it
- Take the nanoclaw code path unconditionally (repo picker hidden, etc.)

### Estimated Savings

| Component | Lines removed |
|-----------|--------------|
| DirectAdapter + ClaudeRunner + tests | ~500 |
| probe.js + hardware.js | ~280 |
| Backend config cleanup | ~80 |
| **Total** | **~860** |

## Part 2: R1 E2E Test Harness

### Overview

A pytest-based E2E suite that emulates the R1's two interfaces against a local
docker-compose stack with a mock Claude CLI (no API key needed).

### Architecture

```
tests/e2e/
  conftest.py           -- docker-compose up/down, health wait, auth helpers
  test_voice_e2e.py     -- OpenClaw WebSocket protocol emulation
  test_creation_e2e.py  -- Playwright headless browser at 240x282
  test_pipeline_e2e.py  -- Full NanoClaw round-trip
  mock-claude            -- Fake claude binary (canned stream-json output)
  docker-compose.test.yml -- Override: mounts mock-claude, disables real API
```

### Test Coverage

**Voice PTT (`test_voice_e2e.py`):**
- WebSocket connect, challenge, auth handshake
- `chat.send` request, verify `chat-ack`
- Verify `chat-event` deltas and `final` arrive
- Keepalive tick verification

**Creation UI (`test_creation_e2e.py`):**
- Playwright loads `/creation/?token=...` at 240x282 viewport
- Session list renders
- Open session, SSE events arrive and render as chat messages
- Monitor view loads and shows agent status

**Full pipeline (`test_pipeline_e2e.py`):**
- Voice `chat.send` triggers NanoClaw IPC pickup
- Mock agent runs, posts callback to Warren
- SSE and WebSocket both receive the response
- Message persists in database

### Mock Claude CLI

A shell script or Python script placed in agent containers that:
- Reads the `-p` argument (the user message)
- Outputs canned `stream-json` lines (status, text, result)
- Exits 0

This makes tests fast (~seconds), deterministic, and free.

### Docker Compose Test Override

`docker-compose.test.yml` overrides the base compose to:
- Mount `mock-claude` as `/usr/local/bin/claude` in agent containers
- Set `ANTHROPIC_API_KEY=sk-test` (mock doesn't use it)
- Set `WARREN_INTERNAL_SECRET=test-secret`
- Expose ports for test client access

## What Stays Untouched

- Voice channel (PTT + Creation UI)
- Monitor view and endpoints
- SessionBus, lifecycle, auth, database
- NanoClawAdapter, IPC, nanoclaw_db
- All NanoClaw submodule code
- Notify overlay, command palette
