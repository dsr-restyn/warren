# Warren Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a server + R1 Creation that lets you talk to Claude Code from a Rabbit R1 device.

**Architecture:** FastAPI server manages Claude Code CLI as subprocesses (one per message, `--resume` for continuity). R1 Creation is a 240x282px WebView that communicates via `fetch()` + SSE. Each message spawns `claude -p "msg" --output-format stream-json --resume <id>`, stdout is parsed into SSE events streamed to the client.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, aiosqlite, pydantic-settings, PyYAML, qrcode, pytest + pytest-asyncio. R1 client: vanilla HTML/CSS/JS.

**Repo:** `/home/dakota/Work/github/dsr-restyn/warren`

**Design doc:** `docs/plans/2026-02-18-warren-design.md`

---

### Task 1: Project Bootstrap + Config

**Files:**
- Create: `server/pyproject.toml`
- Create: `server/src/warren/__init__.py`
- Create: `server/src/warren/__main__.py`
- Create: `server/src/warren/config.py`
- Create: `server/config.yaml.example`
- Create: `server/tests/__init__.py`
- Create: `server/tests/test_config.py`

**Step 1: Write `server/pyproject.toml`**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "warren"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn>=0.30.0",
    "aiosqlite>=0.20.0",
    "pydantic-settings>=2.0.0",
    "pyyaml>=6.0",
    "qrcode[pil]>=7.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.24.0",
    "httpx>=0.27.0",
    "ruff>=0.8.0",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
select = ["E", "F", "I", "W"]

[tool.hatch.build.targets.wheel]
packages = ["src/warren"]
```

**Step 2: Write `server/config.yaml.example`**

```yaml
repos:
  my-project:
    path: /home/user/projects/my-project

max_concurrent_sessions: 4
idle_timeout_minutes: 10
suspend_timeout_hours: 2
cleanup_days: 7
```

**Step 3: Write the failing test**

```python
# server/tests/test_config.py
"""Tests for warren config loading."""

import pytest
import yaml


def test_default_settings():
    """Settings loads with defaults when no env vars set."""
    from warren.config import Settings

    s = Settings(anthropic_api_key="sk-test")
    assert s.host == "0.0.0.0"
    assert s.port == 4030
    assert s.claude_bin == "claude"
    assert s.db_path == "warren.db"


def test_repo_config_from_yaml(tmp_path):
    """Repos loaded from YAML config file."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"agora": {"path": "/home/user/agora"}},
        "max_concurrent_sessions": 2,
    }))

    config = load_config(str(config_file))
    assert "agora" in config.repos
    assert config.repos["agora"].path == "/home/user/agora"
    assert config.max_concurrent_sessions == 2


def test_missing_config_file_raises():
    """Missing config file raises FileNotFoundError."""
    from warren.config import load_config

    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/config.yaml")


def test_repo_config_validates_path_exists(tmp_path):
    """Repo paths are stored as-is (validated at startup, not load time)."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/nonexistent/path"}},
    }))

    config = load_config(str(config_file))
    assert config.repos["test"].path == "/nonexistent/path"
```

**Step 4: Run tests to verify they fail**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv sync --extra dev && uv run pytest tests/test_config.py -v`
Expected: FAIL (module not found)

**Step 5: Write minimal implementation**

```python
# server/src/warren/__init__.py
"""Warren: Talk to Claude Code from Rabbit R1."""

# server/src/warren/__main__.py
"""Entry point: python -m warren"""

import uvicorn
from warren.config import Settings

def main():
    settings = Settings()
    uvicorn.run("warren.app:app", host=settings.host, port=settings.port, reload=True)

if __name__ == "__main__":
    main()

# server/src/warren/config.py
"""Configuration from environment variables and YAML."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings


class RepoConfig(BaseModel):
    path: str


class WarrenConfig(BaseModel):
    """Loaded from config.yaml."""

    repos: dict[str, RepoConfig] = {}
    max_concurrent_sessions: int = 4
    idle_timeout_minutes: int = 10
    suspend_timeout_hours: int = 2
    cleanup_days: int = 7


class Settings(BaseSettings):
    """Loaded from environment variables."""

    model_config = {"env_prefix": "WARREN_"}

    host: str = "0.0.0.0"
    port: int = 4030
    claude_bin: str = "claude"
    db_path: str = "warren.db"
    config_path: str = "config.yaml"
    anthropic_api_key: str = ""


def load_config(path: str) -> WarrenConfig:
    """Load repo configuration from YAML file."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with open(p) as f:
        data = yaml.safe_load(f) or {}
    return WarrenConfig(**data)
```

**Step 6: Run tests to verify they pass**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_config.py -v`
Expected: 4 PASS

**Step 7: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/
git commit -m "feat: project bootstrap with config and settings"
```

---

### Task 2: SQLite Database Layer

**Files:**
- Create: `server/src/warren/db.py`
- Create: `server/tests/test_db.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_db.py
"""Tests for SQLite database operations."""

import pytest


@pytest.fixture
async def db():
    """In-memory database for testing."""
    from warren.db import Database

    database = Database(":memory:")
    await database.initialize()
    yield database
    await database.close()


class TestSessionCRUD:
    async def test_create_session(self, db):
        session = await db.create_session(
            session_id="abc123",
            name="test session",
            repo="agora",
        )
        assert session["id"] == "abc123"
        assert session["name"] == "test session"
        assert session["repo"] == "agora"
        assert session["status"] == "active"

    async def test_list_sessions(self, db):
        await db.create_session("s1", "first", "agora")
        await db.create_session("s2", "second", "polis")
        sessions = await db.list_sessions()
        assert len(sessions) == 2

    async def test_get_session(self, db):
        await db.create_session("s1", "test", "agora")
        session = await db.get_session("s1")
        assert session is not None
        assert session["name"] == "test"

    async def test_get_missing_session_returns_none(self, db):
        session = await db.get_session("nonexistent")
        assert session is None

    async def test_update_status(self, db):
        await db.create_session("s1", "test", "agora")
        await db.update_status("s1", "suspended")
        session = await db.get_session("s1")
        assert session["status"] == "suspended"

    async def test_touch_session(self, db):
        await db.create_session("s1", "test", "agora")
        original = await db.get_session("s1")
        await db.touch("s1")
        updated = await db.get_session("s1")
        assert updated["last_active"] >= original["last_active"]

    async def test_delete_session(self, db):
        await db.create_session("s1", "test", "agora")
        await db.delete_session("s1")
        session = await db.get_session("s1")
        assert session is None

    async def test_list_by_status(self, db):
        await db.create_session("s1", "active one", "agora")
        await db.create_session("s2", "suspended one", "polis")
        await db.update_status("s2", "suspended")
        active = await db.list_sessions(status="active")
        assert len(active) == 1
        assert active[0]["id"] == "s1"


class TestDeviceTokens:
    async def test_store_and_validate_token(self, db):
        await db.store_device_token("tok123", "Dakota's R1")
        assert await db.validate_device_token("tok123") is True

    async def test_invalid_token_rejected(self, db):
        assert await db.validate_device_token("bogus") is False

    async def test_revoke_token(self, db):
        await db.store_device_token("tok123", "R1")
        await db.revoke_device_token("tok123")
        assert await db.validate_device_token("tok123") is False


class TestPairingTokens:
    async def test_store_and_consume_pairing_token(self, db):
        await db.store_pairing_token("pair123", expires_seconds=300)
        assert await db.consume_pairing_token("pair123") is True

    async def test_consumed_token_cannot_be_reused(self, db):
        await db.store_pairing_token("pair123", expires_seconds=300)
        await db.consume_pairing_token("pair123")
        assert await db.consume_pairing_token("pair123") is False

    async def test_expired_token_rejected(self, db):
        await db.store_pairing_token("pair123", expires_seconds=-1)
        assert await db.consume_pairing_token("pair123") is False
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_db.py -v`
Expected: FAIL (module not found)

**Step 3: Write minimal implementation**

```python
# server/src/warren/db.py
"""SQLite database for sessions and auth tokens."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import aiosqlite


class Database:
    def __init__(self, path: str):
        self._path = path
        self._db: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        self._db = await aiosqlite.connect(self._path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                repo TEXT NOT NULL,
                status TEXT DEFAULT 'active',
                created_at TEXT NOT NULL,
                last_active TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS device_tokens (
                token TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pairing_tokens (
                token TEXT PRIMARY KEY,
                expires_at TEXT NOT NULL,
                consumed INTEGER DEFAULT 0
            );
        """)

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    # -- Sessions --

    async def create_session(self, session_id: str, name: str, repo: str) -> dict:
        now = self._now()
        await self._db.execute(
            "INSERT INTO sessions (id, name, repo, status, created_at, last_active) "
            "VALUES (?, ?, ?, 'active', ?, ?)",
            (session_id, name, repo, now, now),
        )
        await self._db.commit()
        return {"id": session_id, "name": name, "repo": repo, "status": "active",
                "created_at": now, "last_active": now}

    async def list_sessions(self, status: str | None = None) -> list[dict]:
        if status:
            cursor = await self._db.execute(
                "SELECT * FROM sessions WHERE status = ? ORDER BY last_active DESC", (status,)
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM sessions WHERE status != 'terminated' ORDER BY last_active DESC"
            )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_session(self, session_id: str) -> dict | None:
        cursor = await self._db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def update_status(self, session_id: str, status: str) -> None:
        await self._db.execute(
            "UPDATE sessions SET status = ?, last_active = ? WHERE id = ?",
            (status, self._now(), session_id),
        )
        await self._db.commit()

    async def touch(self, session_id: str) -> None:
        await self._db.execute(
            "UPDATE sessions SET last_active = ? WHERE id = ?", (self._now(), session_id)
        )
        await self._db.commit()

    async def delete_session(self, session_id: str) -> None:
        await self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await self._db.commit()

    # -- Device Tokens --

    async def store_device_token(self, token: str, name: str) -> None:
        await self._db.execute(
            "INSERT INTO device_tokens (token, name, created_at) VALUES (?, ?, ?)",
            (token, name, self._now()),
        )
        await self._db.commit()

    async def validate_device_token(self, token: str) -> bool:
        cursor = await self._db.execute(
            "SELECT 1 FROM device_tokens WHERE token = ?", (token,)
        )
        return await cursor.fetchone() is not None

    async def revoke_device_token(self, token: str) -> None:
        await self._db.execute("DELETE FROM device_tokens WHERE token = ?", (token,))
        await self._db.commit()

    # -- Pairing Tokens --

    async def store_pairing_token(self, token: str, expires_seconds: int = 300) -> None:
        expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_seconds)).isoformat()
        await self._db.execute(
            "INSERT INTO pairing_tokens (token, expires_at) VALUES (?, ?)",
            (token, expires_at),
        )
        await self._db.commit()

    async def consume_pairing_token(self, token: str) -> bool:
        now = self._now()
        cursor = await self._db.execute(
            "SELECT * FROM pairing_tokens WHERE token = ? AND consumed = 0 AND expires_at > ?",
            (token, now),
        )
        row = await cursor.fetchone()
        if not row:
            return False
        await self._db.execute(
            "UPDATE pairing_tokens SET consumed = 1 WHERE token = ?", (token,)
        )
        await self._db.commit()
        return True
```

**Step 4: Run tests to verify they pass**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_db.py -v`
Expected: 11 PASS

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/src/warren/db.py server/tests/test_db.py
git commit -m "feat: SQLite database layer for sessions and auth tokens"
```

---

### Task 3: Auth — QR Pairing and Middleware

**Files:**
- Create: `server/src/warren/auth.py`
- Create: `server/tests/test_auth.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_auth.py
"""Tests for auth: QR pairing and token middleware."""

import pytest


@pytest.fixture
async def db():
    from warren.db import Database

    database = Database(":memory:")
    await database.initialize()
    yield database
    await database.close()


class TestGeneratePairingToken:
    async def test_generates_hex_token(self, db):
        from warren.auth import generate_pairing_token

        token = await generate_pairing_token(db)
        assert len(token) == 64  # 32 bytes hex
        assert all(c in "0123456789abcdef" for c in token)

    async def test_token_is_consumable(self, db):
        from warren.auth import generate_pairing_token

        token = await generate_pairing_token(db)
        assert await db.consume_pairing_token(token) is True


class TestConfirmPairing:
    async def test_valid_token_returns_device_token(self, db):
        from warren.auth import generate_pairing_token, confirm_pairing

        pairing_token = await generate_pairing_token(db)
        result = await confirm_pairing(db, pairing_token, device_name="My R1")
        assert "device_token" in result
        assert await db.validate_device_token(result["device_token"]) is True

    async def test_invalid_token_returns_none(self, db):
        from warren.auth import confirm_pairing

        result = await confirm_pairing(db, "bogus", device_name="R1")
        assert result is None

    async def test_reused_token_returns_none(self, db):
        from warren.auth import generate_pairing_token, confirm_pairing

        pairing_token = await generate_pairing_token(db)
        await confirm_pairing(db, pairing_token, device_name="R1")
        result = await confirm_pairing(db, pairing_token, device_name="R1 again")
        assert result is None


class TestQRCode:
    def test_generate_qr_returns_png_bytes(self):
        from warren.auth import generate_qr_png

        png_data = generate_qr_png("https://warren.example.com", "abc123")
        assert png_data[:8] == b"\x89PNG\r\n\x1a\n"  # PNG header

    def test_qr_encodes_url_and_token(self):
        from warren.auth import _qr_payload

        payload = _qr_payload("https://warren.example.com", "abc123")
        assert "warren.example.com" in payload
        assert "abc123" in payload
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_auth.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

```python
# server/src/warren/auth.py
"""QR pairing and device token authentication."""

from __future__ import annotations

import io
import json
import secrets

import qrcode

from warren.db import Database


async def generate_pairing_token(db: Database, expires_seconds: int = 300) -> str:
    """Generate a one-time pairing token and store it."""
    token = secrets.token_hex(32)
    await db.store_pairing_token(token, expires_seconds=expires_seconds)
    return token


async def confirm_pairing(
    db: Database, pairing_token: str, device_name: str
) -> dict | None:
    """Exchange a pairing token for a persistent device token."""
    if not await db.consume_pairing_token(pairing_token):
        return None
    device_token = secrets.token_hex(32)
    await db.store_device_token(device_token, device_name)
    return {"device_token": device_token}


def _qr_payload(server_url: str, pairing_token: str) -> str:
    """Build the JSON payload encoded in the QR code."""
    return json.dumps({"url": server_url, "token": pairing_token})


def generate_qr_png(server_url: str, pairing_token: str) -> bytes:
    """Generate a QR code PNG encoding the server URL and pairing token."""
    payload = _qr_payload(server_url, pairing_token)
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
```

**Step 4: Run tests to verify they pass**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_auth.py -v`
Expected: 6 PASS

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/src/warren/auth.py server/tests/test_auth.py
git commit -m "feat: QR pairing and device token auth"
```

---

### Task 4: Claude CLI Process Runner

This is the core — spawning `claude` as a subprocess and streaming its output.

**Files:**
- Create: `server/src/warren/claude_runner.py`
- Create: `server/tests/test_claude_runner.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_claude_runner.py
"""Tests for Claude CLI subprocess management."""

import json
import pytest


class TestBuildCommand:
    async def test_new_session(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/agora",
            session_id=None,
        )
        assert "claude" in cmd
        assert "-p" in cmd
        assert "hello" in cmd
        assert "--output-format" in cmd
        assert "stream-json" in cmd

    async def test_resume_session(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="continue",
            repo_path="/home/user/agora",
            session_id="abc123",
        )
        assert "--resume" in cmd
        assert "abc123" in cmd


class TestParseStreamLine:
    async def test_text_content(self):
        from warren.claude_runner import parse_stream_line

        line = json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "Hello world"}]},
        })
        event = parse_stream_line(line)
        assert event is not None
        assert event["type"] == "text"

    async def test_tool_use(self):
        from warren.claude_runner import parse_stream_line

        line = json.dumps({
            "type": "assistant",
            "message": {"content": [
                {"type": "tool_use", "name": "Edit", "input": {"file_path": "/app.py"}}
            ]},
        })
        event = parse_stream_line(line)
        assert event is not None
        assert event["type"] == "tool"

    async def test_ignores_unknown(self):
        from warren.claude_runner import parse_stream_line

        event = parse_stream_line('{"type": "system", "data": "init"}')
        assert event is None or event["type"] in ("text", "tool", "status", "result", "error")

    async def test_invalid_json_returns_none(self):
        from warren.claude_runner import parse_stream_line

        event = parse_stream_line("not json at all")
        assert event is None


class TestRunnerActiveCount:
    async def test_starts_at_zero(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        assert runner.active_count == 0
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_claude_runner.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

```python
# server/src/warren/claude_runner.py
"""Manage Claude Code CLI subprocesses."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator

logger = logging.getLogger(__name__)


def parse_stream_line(line: str) -> dict | None:
    """Parse a single line of claude --output-format stream-json output.

    Returns a structured event dict or None if the line should be skipped.
    The exact stream format may vary by Claude Code version -- this parser
    extracts what it can and skips what it doesn't recognize.
    """
    try:
        data = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None

    msg_type = data.get("type")

    # Assistant message with content blocks
    if msg_type == "assistant":
        content = data.get("message", {}).get("content", [])
        for block in content:
            if block.get("type") == "text":
                return {"type": "text", "content": block.get("text", "")}
            if block.get("type") == "tool_use":
                return {
                    "type": "tool",
                    "action": block.get("name", "unknown"),
                    "file": block.get("input", {}).get("file_path"),
                    "cmd": block.get("input", {}).get("command"),
                }

    # Result message (final output)
    if msg_type == "result":
        return {
            "type": "result",
            "summary": data.get("result", ""),
            "session_id": data.get("session_id"),
        }

    return None


class ClaudeRunner:
    """Manages Claude Code CLI subprocess invocations."""

    def __init__(self, claude_bin: str = "claude", max_concurrent: int = 4):
        self._claude_bin = claude_bin
        self._max_concurrent = max_concurrent
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._active: dict[str, asyncio.subprocess.Process] = {}

    @property
    def active_count(self) -> int:
        return len(self._active)

    def _build_command(
        self,
        message: str,
        repo_path: str,
        session_id: str | None = None,
    ) -> list[str]:
        """Build the claude CLI command."""
        cmd = [
            self._claude_bin,
            "-p", message,
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions",
        ]
        if session_id:
            cmd.extend(["--resume", session_id])
        return cmd

    async def run(
        self,
        message: str,
        repo_path: str,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Run a claude command and yield parsed events.

        Each invocation is a separate subprocess. For multi-turn sessions,
        pass the session_id from the first invocation's result event.
        """
        async with self._semaphore:
            cmd = self._build_command(message, repo_path, session_id)
            logger.info("Spawning claude: %s (cwd=%s)", " ".join(cmd[:4]) + "...", repo_path)

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=repo_path,
            )

            key = run_id or str(id(proc))
            self._active[key] = proc

            try:
                yield {"type": "status", "state": "working"}

                async for raw_line in proc.stdout:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    event = parse_stream_line(line)
                    if event:
                        yield event

                await proc.wait()

                if proc.returncode != 0:
                    stderr = await proc.stderr.read()
                    yield {
                        "type": "error",
                        "message": stderr.decode("utf-8", errors="replace").strip()
                            or f"claude exited with code {proc.returncode}",
                    }

                yield {"type": "status", "state": "waiting"}
            finally:
                self._active.pop(key, None)
                if proc.returncode is None:
                    proc.terminate()
```

**Step 4: Run tests to verify they pass**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_claude_runner.py -v`
Expected: 7 PASS

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/src/warren/claude_runner.py server/tests/test_claude_runner.py
git commit -m "feat: Claude CLI subprocess runner with stream parsing"
```

---

### Task 5: FastAPI App + API Endpoints

Wire everything together into the HTTP API.

**Files:**
- Create: `server/src/warren/app.py`
- Create: `server/tests/test_app.py`

**Step 1: Write the failing tests**

```python
# server/tests/test_app.py
"""Tests for FastAPI endpoints."""

import pytest
import yaml
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def client(tmp_path):
    """Test client with in-memory DB and mock config."""
    from warren.app import create_app
    from warren.config import Settings

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test-repo": {"path": str(tmp_path)}},
        "max_concurrent_sessions": 2,
    }))

    settings = Settings(
        anthropic_api_key="sk-test",
        db_path=str(tmp_path / "test.db"),
        config_path=str(config_file),
    )
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


class TestHealth:
    async def test_health_endpoint(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"


class TestRepos:
    async def test_list_repos_requires_auth(self, client):
        resp = await client.get("/repos")
        assert resp.status_code == 401

    async def test_list_repos_with_auth(self, client):
        # Pair first
        pair_resp = await client.get("/pair")
        assert pair_resp.status_code == 200
        token_data = pair_resp.json()

        confirm_resp = await client.post("/pair/confirm", json={
            "pairing_token": token_data["pairing_token"],
            "device_name": "test",
        })
        assert confirm_resp.status_code == 200
        device_token = confirm_resp.json()["device_token"]

        # Now list repos
        resp = await client.get(
            "/repos",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        assert resp.status_code == 200
        repos = resp.json()
        assert "test-repo" in repos


class TestPairing:
    async def test_pair_returns_token(self, client):
        resp = await client.get("/pair")
        assert resp.status_code == 200
        data = resp.json()
        assert "pairing_token" in data

    async def test_confirm_pairing(self, client):
        pair_resp = await client.get("/pair")
        token = pair_resp.json()["pairing_token"]

        resp = await client.post("/pair/confirm", json={
            "pairing_token": token,
            "device_name": "My R1",
        })
        assert resp.status_code == 200
        assert "device_token" in resp.json()

    async def test_confirm_invalid_token(self, client):
        resp = await client.post("/pair/confirm", json={
            "pairing_token": "bogus",
            "device_name": "R1",
        })
        assert resp.status_code == 401


class TestSessions:
    async def _auth_header(self, client) -> dict:
        """Helper: pair and return auth headers."""
        pair = await client.get("/pair")
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_list_sessions_empty(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/sessions", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_create_session_missing_repo(self, client):
        headers = await self._auth_header(client)
        resp = await client.post(
            "/sessions",
            json={"repo": "nonexistent", "message": "hello"},
            headers=headers,
        )
        assert resp.status_code == 404
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_app.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

Implement `server/src/warren/app.py` with:
- `create_app(settings)` factory pattern
- Lifespan: initialize DB, load config, create ClaudeRunner
- Auth dependency (`require_auth`) checking Bearer token against DB
- All endpoints from the design: `/health`, `/pair`, `/pair/qr`, `/pair/confirm`, `/repos`, `/sessions` (list), `/sessions` (create — returns 501 stub for now), `/sessions/{id}/msg` (501 stub), `/sessions/{id}/stream` (501 stub), `/sessions/{id}` (delete)

Session create, message, and stream endpoints return 501 stubs — implemented in Task 6.

**Step 4: Run tests to verify they pass**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_app.py -v`
Expected: 7 PASS

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: FastAPI app with pairing, repos, and session endpoints"
```

---

### Task 6: SSE Streaming + Session Create/Message

The real-time core — create sessions, send messages, stream output via SSE.

**Files:**
- Modify: `server/src/warren/app.py` (replace 501 stubs)
- Modify: `server/pyproject.toml` (add `sse-starlette`)
- Create: `server/tests/test_streaming.py`

**Step 1: Add `sse-starlette>=2.0.0` to dependencies in `server/pyproject.toml`**

**Step 2: Write the failing tests**

```python
# server/tests/test_streaming.py
"""Tests for SSE streaming and session creation."""

import pytest
import yaml
from unittest.mock import patch
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def authed_client(tmp_path):
    """Test client with auth already done."""
    from warren.app import create_app
    from warren.config import Settings

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test-repo": {"path": str(tmp_path)}},
    }))

    settings = Settings(
        anthropic_api_key="sk-test",
        db_path=str(tmp_path / "test.db"),
        config_path=str(config_file),
    )
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        # Pair to get auth
        pair = await c.get("/pair")
        token = pair.json()["pairing_token"]
        confirm = await c.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test",
        })
        device_token = confirm.json()["device_token"]
        c.headers["Authorization"] = f"Bearer {device_token}"
        yield c


class TestCreateSession:
    async def test_create_returns_session_id(self, authed_client):
        """Mock the claude runner to avoid spawning real processes."""
        async def mock_run(*args, **kwargs):
            yield {"type": "status", "state": "working"}
            yield {"type": "result", "session_id": "mock-session-123", "summary": "Done"}
            yield {"type": "status", "state": "waiting"}

        with patch("warren.app.ClaudeRunner.run", side_effect=mock_run):
            resp = await authed_client.post("/sessions", json={
                "repo": "test-repo",
                "message": "hello",
                "name": "test session",
            })
            assert resp.status_code == 200
            data = resp.json()
            assert "session_id" in data

    async def test_unknown_repo_returns_404(self, authed_client):
        resp = await authed_client.post("/sessions", json={
            "repo": "nonexistent",
            "message": "hello",
        })
        assert resp.status_code == 404


class TestSSEStream:
    async def test_nonexistent_session_returns_404(self, authed_client):
        resp = await authed_client.get("/sessions/nonexistent/stream")
        assert resp.status_code == 404
```

**Step 3: Implement session create, message, and SSE streaming**

Key implementation details:
- In-memory `dict[str, asyncio.Queue]` maps session IDs to event queues
- `POST /sessions`: validate repo, generate temp run ID, run claude in background task, capture `session_id` from result event, store in DB, return session info
- `POST /sessions/{id}/msg`: look up session, run claude with `--resume`, push events to queue
- `GET /sessions/{id}/stream`: SSE endpoint reading from the session's queue, formatted as `text/event-stream`
- Use `sse-starlette` for clean SSE responses, or manual `StreamingResponse`

**Step 4: Run all tests**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/ -v`
Expected: ALL PASS

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/
git commit -m "feat: SSE streaming, session creation, and message handling"
```

---

### Task 7: Session Lifecycle Manager

Background task that manages idle/suspended/terminated transitions.

**Files:**
- Create: `server/src/warren/lifecycle.py`
- Create: `server/tests/test_lifecycle.py`
- Modify: `server/src/warren/app.py` (add lifecycle to lifespan)

**Step 1: Write the failing tests**

```python
# server/tests/test_lifecycle.py
"""Tests for session lifecycle management."""

import pytest
from datetime import datetime, timedelta, timezone


@pytest.fixture
async def db():
    from warren.db import Database

    database = Database(":memory:")
    await database.initialize()
    yield database
    await database.close()


class TestLifecycleSweep:
    async def test_idle_sessions_marked(self, db):
        from warren.lifecycle import sweep_sessions

        await db.create_session("s1", "test", "agora")
        old_time = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
        await db._db.execute(
            "UPDATE sessions SET last_active = ? WHERE id = ?", (old_time, "s1")
        )
        await db._db.commit()

        changes = await sweep_sessions(db, idle_minutes=10, suspend_hours=2, cleanup_days=7)
        session = await db.get_session("s1")
        assert session["status"] == "idle"
        assert changes["idled"] == 1

    async def test_suspended_after_timeout(self, db):
        from warren.lifecycle import sweep_sessions

        await db.create_session("s1", "test", "agora")
        old_time = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        await db._db.execute(
            "UPDATE sessions SET last_active = ?, status = 'idle' WHERE id = ?",
            (old_time, "s1"),
        )
        await db._db.commit()

        changes = await sweep_sessions(db, idle_minutes=10, suspend_hours=2, cleanup_days=7)
        session = await db.get_session("s1")
        assert session["status"] == "suspended"
        assert changes["suspended"] == 1

    async def test_recent_session_untouched(self, db):
        from warren.lifecycle import sweep_sessions

        await db.create_session("s1", "test", "agora")
        changes = await sweep_sessions(db, idle_minutes=10, suspend_hours=2, cleanup_days=7)
        session = await db.get_session("s1")
        assert session["status"] == "active"
        assert changes["idled"] == 0
```

**Step 2: Run tests to verify they fail**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/test_lifecycle.py -v`
Expected: FAIL

**Step 3: Write implementation**

```python
# server/src/warren/lifecycle.py
"""Session lifecycle management -- background sweep task."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from warren.db import Database

logger = logging.getLogger(__name__)


async def sweep_sessions(
    db: Database,
    idle_minutes: int = 10,
    suspend_hours: int = 2,
    cleanup_days: int = 7,
) -> dict:
    """Run one lifecycle sweep. Returns counts of transitions."""
    now = datetime.now(timezone.utc)
    idle_threshold = (now - timedelta(minutes=idle_minutes)).isoformat()
    suspend_threshold = (now - timedelta(hours=suspend_hours)).isoformat()
    cleanup_threshold = (now - timedelta(days=cleanup_days)).isoformat()
    changes = {"idled": 0, "suspended": 0, "terminated": 0}

    sessions = await db.list_sessions()
    for s in sessions:
        if s["status"] == "active" and s["last_active"] < idle_threshold:
            await db.update_status(s["id"], "idle")
            changes["idled"] += 1
        elif s["status"] == "idle" and s["last_active"] < suspend_threshold:
            await db.update_status(s["id"], "suspended")
            changes["suspended"] += 1
        elif s["status"] == "suspended" and s["last_active"] < cleanup_threshold:
            await db.update_status(s["id"], "terminated")
            changes["terminated"] += 1

    return changes


async def lifecycle_loop(db: Database, interval: int = 60, **kwargs) -> None:
    """Run sweep_sessions on a loop. Intended as a background task."""
    while True:
        try:
            changes = await sweep_sessions(db, **kwargs)
            total = sum(changes.values())
            if total:
                logger.info("Lifecycle sweep: %s", changes)
        except Exception:
            logger.exception("Lifecycle sweep failed")
        await asyncio.sleep(interval)
```

**Step 4: Wire into app lifespan and run tests**

Add `lifecycle_loop` as a background task in `app.py` lifespan.

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run pytest tests/ -v`
Expected: ALL PASS

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/
git commit -m "feat: session lifecycle management with background sweep"
```

---

### Task 8: R1 Creation (Client)

The 240x282px web app that runs on the Rabbit R1.

**Files:**
- Create: `creation/index.html`
- Create: `creation/css/styles.css`
- Create: `creation/js/app.js`
- Create: `creation/js/api.js`
- Create: `creation/js/hardware.js`

No automated tests for vanilla JS. Verify by opening in a browser resized to 240x282.

**Step 1: Write `creation/index.html`**

Single-page app with three views (sessions list, chat, new session), hidden/shown via JS. Viewport locked to 240x282. Dark theme. Include R1 Creations SDK hooks.

**Step 2: Write `creation/css/styles.css`**

Minimal: 12-14px fonts, tight padding, dark background (#1a1a1a), light text (#e0e0e0). Status dots (green=active, yellow=idle, gray=suspended). Hardware-accelerated scrolling.

**Step 3: Write `creation/js/api.js`**

Functions: `pair(serverUrl, pairingToken)`, `fetchRepos()`, `createSession(repo, message, name)`, `sendMessage(sessionId, message)`, `streamSession(sessionId, onEvent)` (EventSource), `listSessions()`. All include Bearer auth from `creationStorage.secure`.

**Step 4: Write `creation/js/hardware.js`**

Bind: `scrollUp/scrollDown` (navigate/scroll), `sideClick` (select/send), `longPressStart/longPressEnd` (PTT indicator).

**Step 5: Write `creation/js/app.js`**

View router: `showView('sessions'|'chat'|'new')`. Session list rendering. Chat rendering (parse SSE event types). New session form with repo dropdown.

**Step 6: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add creation/
git commit -m "feat: R1 Creation client (240x282 WebView)"
```

---

### Task 9: Dockerfile + CI + CLAUDE.md

**Files:**
- Create: `server/Dockerfile`
- Create: `docker-compose.yml`
- Create: `.github/workflows/ci.yml`
- Create: `CLAUDE.md`

**Step 1: Write `server/Dockerfile`**

Python 3.11-slim base. Install git, gh, Claude Code standalone binary. pip install warren. Non-root user. Expose 4030.

**Step 2: Write `docker-compose.yml`**

As specified in design doc: volume mounts for repos, SSH, git config, claude config, warren data. Environment variables for API key and config paths.

**Step 3: Write `.github/workflows/ci.yml`**

```yaml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: cd server && uv sync --extra dev
      - run: cd server && uv run ruff check src/ tests/
      - run: cd server && uv run pytest tests/ -v
```

**Step 4: Write `CLAUDE.md`**

```markdown
# CLAUDE.md

## What is this

Warren bridges Rabbit R1 to Claude Code sessions over HTTPS. A FastAPI server
manages Claude Code CLI subprocesses. An R1 Creation provides the 240x282 UI.

## Commands

cd server && uv sync --extra dev    # Setup
cd server && uv run ruff check src/ tests/   # Lint
cd server && uv run pytest tests/ -v         # Test
cd server && uv run python -m warren         # Run

## Architecture

server/src/warren/
  app.py            # FastAPI, endpoints, SSE
  sessions.py       # (reserved)
  claude_runner.py  # Claude CLI subprocess manager
  lifecycle.py      # Background session lifecycle sweep
  auth.py           # QR pairing, device tokens
  db.py             # SQLite (sessions, tokens)
  config.py         # pydantic-settings + YAML

creation/           # R1 WebView (vanilla HTML/CSS/JS)
```

**Step 5: Commit**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/Dockerfile docker-compose.yml .github/ CLAUDE.md
git commit -m "feat: Dockerfile, CI, and project documentation"
```

---

### Task 10: Integration Test + Push

**Files:**
- Create: `server/tests/test_integration.py`

**Step 1: Write end-to-end integration test**

Full flow with mocked Claude runner: pair device, list repos, create session, verify session in list, send message, verify events, terminate session.

**Step 2: Run full test suite and lint**

Run: `cd /home/dakota/Work/github/dsr-restyn/warren/server && uv run ruff check src/ tests/ && uv run pytest tests/ -v`
Expected: ALL PASS, lint clean

**Step 3: Commit and push**

```bash
cd /home/dakota/Work/github/dsr-restyn/warren
git add server/tests/test_integration.py
git commit -m "feat: end-to-end integration test"

gh repo create dsr-restyn/warren --public --source=. --push
```
