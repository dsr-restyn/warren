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
