"""Tests for NanoClaw callback endpoint."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from warren.app import create_app
from warren.config import Settings


@pytest.fixture
async def app_with_callbacks(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("repos: {}\n")

    settings = Settings(
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
    )
    app = create_app(settings)

    async with asyncio.timeout(5):
        async with app.router.lifespan_context(app):
            await app.state.db.store_device_token("test-token", "test-device")
            yield app


class TestNanoClawCallback:
    async def test_callback_pushes_event_to_queue(self, app_with_callbacks):
        app = app_with_callbacks
        session_id = "test-session"
        app.state.event_queues[session_id] = asyncio.Queue()

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/internal/nanoclaw/callback",
                json={"session_id": session_id, "text": "Hello from NanoClaw", "type": "text"},
            )
            assert resp.status_code == 200

        queue = app.state.event_queues[session_id]
        assert not queue.empty()
        event = queue.get_nowait()
        assert event["type"] == "text"
        assert event["content"] == "Hello from NanoClaw"

    async def test_callback_unknown_session_returns_ok(self, app_with_callbacks):
        app = app_with_callbacks

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/internal/nanoclaw/callback",
                json={"session_id": "nonexistent", "text": "hello", "type": "text"},
            )
            assert resp.status_code == 200

    async def test_typing_indicator(self, app_with_callbacks):
        app = app_with_callbacks
        session_id = "test-session"
        app.state.event_queues[session_id] = asyncio.Queue()

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/internal/nanoclaw/typing",
                json={"session_id": session_id, "is_typing": True},
            )
            assert resp.status_code == 200

        queue = app.state.event_queues[session_id]
        event = queue.get_nowait()
        assert event["type"] == "status"
        assert event["state"] == "working"
