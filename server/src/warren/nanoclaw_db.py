"""Read-only access to NanoClaw's SQLite database for monitoring."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import aiosqlite

logger = logging.getLogger(__name__)


class NanoClawDbReader:
    """Read NanoClaw's SQLite database for monitoring data."""

    def __init__(self, db_path: str):
        self._db_path = db_path

    def _exists(self) -> bool:
        return os.path.exists(self._db_path)

    def _uri(self) -> str:
        """Build a file URI for read-only access."""
        return Path(self._db_path).as_uri() + "?mode=ro"

    async def list_tasks(self) -> list[dict]:
        """List all scheduled tasks."""
        if not self._exists():
            return []
        try:
            async with aiosqlite.connect(self._uri(), uri=True) as db:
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
            async with aiosqlite.connect(self._uri(), uri=True) as db:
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
            async with aiosqlite.connect(self._uri(), uri=True) as db:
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
