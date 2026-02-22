# server/tests/test_voice_integration.py
"""Integration tests for voice WebSocket -- full handshake + chat flow."""

import json
import time
from unittest.mock import AsyncMock

import pytest
import yaml
from starlette.testclient import TestClient

from warren.adapters.direct import DirectAdapter
from warren.app import create_app
from warren.bus import SessionBus
from warren.config import Settings, load_config
from warren.db import Database


@pytest.fixture
def voice_app(tmp_path):
    """App with voice_enabled=True, a 'test' repo, and manually initialised state."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp/test"}},
    }))

    settings = Settings(
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        backend="direct",
        admin_token="admin123",
        voice_enabled=True,
    )
    app = create_app(settings)
    return app, settings, tmp_path


@pytest.fixture
async def client(voice_app):
    """Starlette TestClient with DB, adapter (send mocked), and bus initialised."""
    app, settings, tmp_path = voice_app

    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    app.state.db = db
    app.state.config = load_config(settings.config)
    app.state.settings = settings

    adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)
    await adapter.start()
    # Mock send so the adapter never tries to spawn a real subprocess
    adapter.send = AsyncMock()
    app.state.adapter = adapter
    app.state.bus = SessionBus()

    tc = TestClient(app)
    yield tc

    await db.close()


def _get_device_token(client: TestClient) -> str:
    """Helper: create a device token via pairing flow."""
    resp = client.get("/pair", headers={"x-admin-token": "admin123"})
    pairing_token = resp.json()["pairing_token"]
    resp = client.post("/pair/confirm", json={
        "pairing_token": pairing_token,
        "device_name": "test-voice",
    })
    return resp.json()["device_token"]


def _do_handshake(ws, device_token: str) -> dict:
    """Helper: complete the OpenClaw protocol handshake."""
    challenge = json.loads(ws.receive_text())
    assert challenge["type"] == "event"
    assert challenge["event"] == "connect.challenge"
    nonce = challenge["payload"]["nonce"]
    ws.send_text(json.dumps({
        "type": "req",
        "id": "connect-1",
        "method": "connect",
        "params": {
            "minProtocol": 3,
            "maxProtocol": 3,
            "auth": {"token": device_token},
            "client": {"id": "test", "version": "1.0", "platform": "test"},
            "role": "node",
            "device": {"id": "test-device", "nonce": nonce},
        },
    }))
    hello = json.loads(ws.receive_text())
    assert hello["type"] == "res"
    assert hello["ok"] is True
    assert hello["payload"]["type"] == "hello-ok"
    return hello


def _chat_send(ws, message: str) -> None:
    """Helper: send a chat.send request."""
    ws.send_text(json.dumps({
        "type": "req",
        "id": "chat-1",
        "method": "chat.send",
        "params": {
            "sessionKey": "default",
            "message": message,
            "idempotencyKey": "idem-1",
        },
    }))


def test_full_handshake_flow(client):
    """Complete handshake: challenge -> connect -> hello-ok."""
    token = _get_device_token(client)
    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)


def test_chat_send_creates_session(client):
    """Sending chat.send when no sessions exist creates one."""
    token = _get_device_token(client)

    # Verify no sessions exist
    resp = client.get("/sessions", headers={"Authorization": f"Bearer {token}"})
    assert resp.json() == []

    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)
        _chat_send(ws, "hello from voice")
        time.sleep(0.2)

    # Session should now exist
    resp = client.get("/sessions", headers={"Authorization": f"Bearer {token}"})
    sessions = resp.json()
    assert len(sessions) >= 1


def test_chat_send_reuses_existing_session(client):
    """If a session already exists, chat.send routes to it."""
    token = _get_device_token(client)

    # Create a session via HTTP first
    resp = client.post(
        "/sessions",
        json={"repo": "test", "message": "initial"},
        headers={"Authorization": f"Bearer {token}"},
    )
    session_id = resp.json()["session_id"]

    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)
        _chat_send(ws, "follow up from voice")
        time.sleep(0.2)

    # Should still be one session (not two)
    resp = client.get("/sessions", headers={"Authorization": f"Bearer {token}"})
    sessions = resp.json()
    assert len(sessions) == 1
    assert sessions[0]["id"] == session_id


def test_voice_pairing_qr(client):
    """GET /pair/voice/qr returns a PNG image."""
    resp = client.get("/pair/voice/qr", headers={"x-admin-token": "admin123"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content[:4] == b"\x89PNG"


def test_chat_send_saves_message(client):
    """Voice message is persisted in the messages table."""
    token = _get_device_token(client)

    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)
        _chat_send(ws, "persist me")
        time.sleep(0.2)

    # Retrieve the session that was created
    resp = client.get("/sessions", headers={"Authorization": f"Bearer {token}"})
    sessions = resp.json()
    assert len(sessions) == 1
    session_id = sessions[0]["id"]

    # Check messages endpoint
    resp = client.get(
        f"/sessions/{session_id}/messages",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    messages = resp.json()
    user_messages = [m for m in messages if m.get("role") == "user"]
    assert any("persist me" in m["content"] for m in user_messages)


def test_chat_send_calls_adapter(client):
    """Verify chat.send dispatches a BackendMessage to the adapter."""
    token = _get_device_token(client)
    app = client.app

    with client.websocket_connect("/ws/voice") as ws:
        _do_handshake(ws, token)
        _chat_send(ws, "delegate me")
        time.sleep(0.2)

    adapter = app.state.adapter
    assert adapter.send.call_count >= 1
    msg = adapter.send.call_args_list[-1][0][0]
    assert msg.payload["message"] == "delegate me"
