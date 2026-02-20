"""Tests for backend adapter types."""

import asyncio
from unittest.mock import patch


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


class TestNanoClawAdapter:
    async def test_instantiation(self):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir="/tmp/ipc")
        assert adapter._ipc_dir == "/tmp/ipc"

    async def test_start_creates_directories(self, tmp_path):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()
        assert (tmp_path / "ipc" / "warren" / "messages").is_dir()
        assert (tmp_path / "ipc" / "warren" / "tasks").is_dir()

    async def test_send_new_session_writes_ipc_file(self, tmp_path):
        import json

        from warren.adapters import BackendMessage
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()

        await adapter.send(BackendMessage(
            kind="new_session",
            session_id="test-session",
            payload={"message": "hello", "repo_path": "/tmp/test"},
        ))

        msg_dir = tmp_path / "ipc" / "warren" / "messages"
        files = list(msg_dir.glob("*.json"))
        assert len(files) == 1

        with open(files[0]) as f:
            data = json.load(f)
        assert data["text"] == "hello"
        assert data["sender"] == "warren:test-session"

    async def test_send_user_message_writes_ipc_file(self, tmp_path):
        from warren.adapters import BackendMessage
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()

        await adapter.send(BackendMessage(
            kind="user_message",
            session_id="test-session",
            payload={"message": "continue working", "repo_path": "/tmp/test"},
        ))

        msg_dir = tmp_path / "ipc" / "warren" / "messages"
        files = list(msg_dir.glob("*.json"))
        assert len(files) == 1

    async def test_push_callback_yields_event(self, tmp_path):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()

        await adapter.push_callback("session-1", "Hello from NanoClaw")

        async for event in adapter.events():
            assert event.kind == "text"
            assert event.session_id == "session-1"
            assert event.data["content"] == "Hello from NanoClaw"
            break

    async def test_stop_is_clean(self, tmp_path):
        from warren.adapters.nanoclaw import NanoClawAdapter

        adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
        await adapter.start()
        await adapter.stop()  # Should not raise
