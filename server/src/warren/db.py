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
                last_active TEXT NOT NULL,
                claude_session_id TEXT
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
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                role TEXT DEFAULT 'user',
                event_type TEXT,
                event_data TEXT
            );
        """)
        # Migrate existing DBs: add claude_session_id if missing
        try:
            await self._db.execute(
                "ALTER TABLE sessions ADD COLUMN claude_session_id TEXT"
            )
            await self._db.commit()
        except Exception:
            pass  # Column already exists

        # Migrate existing DBs: add role, event_type, event_data to messages
        for col in ["role", "event_type", "event_data"]:
            try:
                await self._db.execute(f"ALTER TABLE messages ADD COLUMN {col} TEXT")
                await self._db.commit()
            except Exception:
                pass  # Column already exists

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

    async def update_claude_session_id(
        self, session_id: str, claude_session_id: str
    ) -> None:
        await self._db.execute(
            "UPDATE sessions SET claude_session_id = ? WHERE id = ?",
            (claude_session_id, session_id),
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

    # -- Messages --

    async def save_message(
        self,
        session_id: str,
        content: str,
        role: str = "user",
        event_type: str | None = None,
        event_data: str | None = None,
    ) -> None:
        await self._db.execute(
            "INSERT INTO messages (session_id, content, created_at, role, event_type, event_data) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, content, self._now(), role, event_type, event_data),
        )
        await self._db.commit()

    async def list_recent_messages(self, limit: int = 20) -> list[dict]:
        cursor = await self._db.execute(
            "SELECT content, MAX(created_at) as created_at "
            "FROM messages GROUP BY content "
            "ORDER BY MAX(created_at) DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_session_messages(self, session_id: str) -> list[dict]:
        cursor = await self._db.execute(
            "SELECT content, created_at, role, event_type, event_data FROM messages "
            "WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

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
