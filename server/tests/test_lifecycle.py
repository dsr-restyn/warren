"""Tests for session lifecycle management."""

from datetime import datetime, timedelta, timezone

import pytest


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
