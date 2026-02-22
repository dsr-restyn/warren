"""Tests for voice WebSocket handler."""

import json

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
    """App with voice_enabled=True and manually initialised state."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({"repos": {}}))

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
async def voice_client(voice_app):
    """Starlette TestClient with DB and adapter initialised."""
    app, settings, tmp_path = voice_app

    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    app.state.db = db
    app.state.config = load_config(settings.config)
    app.state.settings = settings
    adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)
    await adapter.start()
    app.state.adapter = adapter
    app.state.bus = SessionBus()

    client = TestClient(app)
    yield client

    await db.close()


@pytest.fixture
def disabled_app(tmp_path):
    """App with voice_enabled=False."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({"repos": {}}))

    settings = Settings(
        db=str(tmp_path / "disabled.db"),
        config=str(config_file),
        backend="direct",
        admin_token="admin123",
        voice_enabled=False,
    )
    app = create_app(settings)
    return app, settings, tmp_path


@pytest.fixture
async def disabled_client(disabled_app):
    """Starlette TestClient with voice disabled."""
    app, settings, tmp_path = disabled_app

    db = Database(str(tmp_path / "disabled.db"))
    await db.initialize()
    app.state.db = db
    app.state.config = load_config(settings.config)
    app.state.settings = settings
    adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)
    await adapter.start()
    app.state.adapter = adapter
    app.state.bus = SessionBus()

    client = TestClient(app)
    yield client

    await db.close()


def _get_device_token(client: TestClient) -> str:
    """Pair a device and return the device token."""
    resp = client.get("/pair", headers={"x-admin-token": "admin123"})
    pairing_token = resp.json()["pairing_token"]
    resp = client.post(
        "/pair/confirm",
        json={"pairing_token": pairing_token, "device_name": "test-voice"},
    )
    return resp.json()["device_token"]


class TestVoiceDisabled:
    def test_voice_disabled_rejects_connection(self, disabled_client):
        with pytest.raises(Exception):
            with disabled_client.websocket_connect("/ws/voice"):
                pass


class TestVoiceHandshake:
    def test_handshake_sends_challenge(self, voice_client):
        with voice_client.websocket_connect("/ws/voice") as ws:
            msg = json.loads(ws.receive_text())
            assert msg["type"] == "connect.challenge"
            assert "nonce" in msg

    def test_handshake_valid_token(self, voice_client):
        device_token = _get_device_token(voice_client)
        with voice_client.websocket_connect("/ws/voice") as ws:
            challenge = json.loads(ws.receive_text())
            ws.send_text(
                json.dumps(
                    {
                        "type": "connect",
                        "authToken": device_token,
                        "nonce": challenge["nonce"],
                        "protocol": "1.0",
                    }
                )
            )
            hello = json.loads(ws.receive_text())
            assert hello["type"] == "hello-ok"
            assert hello["deviceId"] == device_token[:8]

    def test_handshake_invalid_token(self, voice_client):
        with voice_client.websocket_connect("/ws/voice") as ws:
            challenge = json.loads(ws.receive_text())
            ws.send_text(
                json.dumps(
                    {
                        "type": "connect",
                        "authToken": "bad-token",
                        "nonce": challenge["nonce"],
                        "protocol": "1.0",
                    }
                )
            )
            hello = json.loads(ws.receive_text())
            assert hello["type"] == "hello-error"
            assert hello["reason"] == "invalid token"

    def test_handshake_wrong_message_type(self, voice_client):
        with voice_client.websocket_connect("/ws/voice") as ws:
            ws.receive_text()  # consume challenge
            ws.send_text(
                json.dumps(
                    {
                        "type": "chat.send",
                        "data": {"message": "hi"},
                    }
                )
            )
            hello = json.loads(ws.receive_text())
            assert hello["type"] == "hello-error"
            assert hello["reason"] == "expected connect"

    def test_handshake_invalid_json(self, voice_client):
        with voice_client.websocket_connect("/ws/voice") as ws:
            _ = json.loads(ws.receive_text())  # challenge
            ws.send_text("not valid json {{{")
            hello = json.loads(ws.receive_text())
            assert hello["type"] == "hello-error"
            assert hello["reason"] == "invalid message"
