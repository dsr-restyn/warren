"""Tests for SSE streaming and session creation."""

from unittest.mock import patch

import pytest
import yaml
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def authed_client(tmp_path):
    """Test client with auth already done."""
    from warren.adapters.nanoclaw import NanoClawAdapter
    from warren.app import create_app
    from warren.config import Settings, load_config
    from warren.db import Database

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test-repo": {"path": str(tmp_path)}},
    }))

    settings = Settings(
        anthropic_api_key="sk-test",
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
    )
    app = create_app(settings)

    # Manually initialize state
    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    app.state.db = db
    app.state.config = load_config(str(config_file))
    app.state.settings = settings
    adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
    await adapter.start()
    app.state.adapter = adapter
    app.state.event_queues = {}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        # Pair to get auth
        pair = await c.get("/pair", headers={"X-Admin-Token": "test-admin"})
        token = pair.json()["pairing_token"]
        confirm = await c.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test",
        })
        device_token = confirm.json()["device_token"]
        c.headers["Authorization"] = f"Bearer {device_token}"
        yield c

    await db.close()


class TestCreateSession:
    async def test_create_returns_session_id(self, authed_client):
        """Mock the adapter to avoid spawning real processes."""
        captured_messages = []

        async def mock_send(message):
            captured_messages.append(message)

        app = authed_client._transport.app
        with patch.object(app.state.adapter, "send", side_effect=mock_send):
            resp = await authed_client.post("/sessions", json={
                "repo": "test-repo",
                "message": "hello",
                "name": "test session",
            })
            assert resp.status_code == 200
            data = resp.json()
            assert "session_id" in data

    async def test_unknown_repo_allowed(self, authed_client):
        """NanoClaw backend allows unknown repos (managed externally)."""
        resp = await authed_client.post("/sessions", json={
            "repo": "nonexistent",
            "message": "hello",
        })
        assert resp.status_code == 200


class TestSSEStream:
    async def test_nonexistent_session_returns_404(self, authed_client):
        resp = await authed_client.get("/sessions/nonexistent/stream")
        assert resp.status_code == 404
