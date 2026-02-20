"""Tests for monitor endpoints."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from warren.app import create_app
from warren.config import Settings


@pytest.fixture
async def monitor_app(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "repos:\n  test-repo:\n    path: /tmp/test\n",
    )

    settings = Settings(
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
    )
    app = create_app(settings)

    async with asyncio.timeout(5):
        async with app.router.lifespan_context(app):
            await app.state.db.store_device_token(
                "test-token", "test-device",
            )
            yield app


@pytest.fixture
def auth_headers():
    return {"Authorization": "Bearer test-token"}


class TestMonitorHealth:
    async def test_requires_auth(self, monitor_app):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/health")
            assert resp.status_code == 401

    async def test_returns_health_status(
        self, monitor_app, auth_headers,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get(
                "/monitor/health", headers=auth_headers,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert "warren" in data
            assert data["warren"]["status"] == "ok"


class TestMonitorAgents:
    async def test_requires_auth(self, monitor_app):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/agents")
            assert resp.status_code == 401

    async def test_returns_active_sessions(
        self, monitor_app, auth_headers,
    ):
        monitor_app.state.event_queues["session-1"] = asyncio.Queue()

        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get(
                "/monitor/agents", headers=auth_headers,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert "active_sessions" in data
            assert "session-1" in data["active_sessions"]


class TestMonitorTasks:
    async def test_requires_auth(self, monitor_app):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/monitor/tasks")
            assert resp.status_code == 401

    async def test_returns_empty_when_no_nanoclaw(
        self, monitor_app, auth_headers,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=monitor_app),
            base_url="http://test",
        ) as client:
            resp = await client.get(
                "/monitor/tasks", headers=auth_headers,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["tasks"] == []
