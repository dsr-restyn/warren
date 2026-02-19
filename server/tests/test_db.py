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


class TestMessages:
    async def test_save_and_list_messages(self, db):
        await db.save_message("s1", "run tests")
        await db.save_message("s1", "fix the bug")
        messages = await db.list_recent_messages(limit=10)
        assert len(messages) == 2
        assert messages[0]["content"] == "fix the bug"  # most recent first
        assert messages[1]["content"] == "run tests"

    async def test_list_messages_respects_limit(self, db):
        for i in range(5):
            await db.save_message("s1", f"msg {i}")
        messages = await db.list_recent_messages(limit=3)
        assert len(messages) == 3

    async def test_list_messages_cross_session(self, db):
        await db.save_message("s1", "from session 1")
        await db.save_message("s2", "from session 2")
        messages = await db.list_recent_messages(limit=10)
        assert len(messages) == 2

    async def test_list_messages_deduplicates(self, db):
        await db.save_message("s1", "run tests")
        await db.save_message("s2", "run tests")
        messages = await db.list_recent_messages(limit=10)
        assert len(messages) == 1
        assert messages[0]["content"] == "run tests"
