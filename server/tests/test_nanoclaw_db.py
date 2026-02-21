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
            group_folder TEXT NOT NULL,
            chat_jid TEXT NOT NULL,
            prompt TEXT NOT NULL,
            schedule_type TEXT NOT NULL,
            schedule_value TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            last_run TEXT,
            next_run TEXT,
            last_result TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_run_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            run_at TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            status TEXT NOT NULL,
            result TEXT,
            error TEXT
        );

        CREATE TABLE IF NOT EXISTS chats (
            jid TEXT PRIMARY KEY,
            name TEXT,
            last_message_time TEXT,
            channel TEXT,
            is_group INTEGER DEFAULT 0
        );

        INSERT INTO scheduled_tasks VALUES (
            'task-1', 'repo-a', 'warren:repo-a', 'daily report', 'cron',
            '0 9 * * *', 'active', '2024-02-19T08:00:00Z',
            '2024-02-20T09:00:00Z', NULL, '2024-02-18T00:00:00Z'
        );
        INSERT INTO scheduled_tasks VALUES (
            'task-2', 'repo-b', 'warren:repo-b', 'backup', 'interval',
            '86400000', 'paused', NULL, NULL, NULL, '2024-02-18T00:00:00Z'
        );

        INSERT INTO chats VALUES
            ('warren:session-1', 'repo-a session', '2024-02-19T12:00:00Z', 'warren', 1),
            ('warren:session-2', 'repo-b session', '2024-02-19T11:00:00Z', 'warren', 1);

        INSERT INTO task_run_logs VALUES
            (1, 'task-1', '2024-02-19T08:00:00Z', 60000, 'completed', 'Report generated', NULL),
            (2, 'task-1', '2024-02-18T08:00:00Z', 55000, 'completed', 'Report generated', NULL);
    """)
    conn.close()
    return db_path


class TestNanoClawDbReader:
    async def test_list_tasks(self, nanoclaw_db):
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(nanoclaw_db)
        tasks = await reader.list_tasks()
        assert len(tasks) == 2
        # NULL next_run sorts first in SQLite, so task-2 (paused) comes first
        task_ids = {t["id"] for t in tasks}
        assert task_ids == {"task-1", "task-2"}
        statuses = {t["id"]: t["status"] for t in tasks}
        assert statuses["task-1"] == "active"
        assert statuses["task-2"] == "paused"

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
