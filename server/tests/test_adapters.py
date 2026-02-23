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
