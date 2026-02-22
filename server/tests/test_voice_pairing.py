# server/tests/test_voice_pairing.py
"""Tests for voice pairing QR endpoint."""

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from warren.adapters.direct import DirectAdapter
from warren.app import create_app
from warren.config import Settings, load_config
from warren.db import Database


async def _make_client(tmp_path, voice_enabled: bool):
    """Create an async test client with manual state init."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({"repos": {}}))

    settings = Settings(
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        backend="direct",
        admin_token="admin123",
        voice_enabled=voice_enabled,
    )
    app = create_app(settings)

    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    app.state.db = db
    app.state.config = load_config(str(config_file))
    app.state.settings = settings
    adapter = DirectAdapter(claude_bin="claude", max_concurrent=2)
    await adapter.start()
    app.state.adapter = adapter

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test"), db


@pytest.fixture
async def client(tmp_path):
    c, db = await _make_client(tmp_path, voice_enabled=True)
    async with c:
        yield c
    await db.close()


async def test_voice_qr_returns_png(client):
    resp = await client.get("/pair/voice/qr", headers={"x-admin-token": "admin123"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content[:4] == b"\x89PNG"


async def test_voice_qr_requires_admin(client):
    resp = await client.get("/pair/voice/qr")
    assert resp.status_code == 403


async def test_voice_qr_fails_when_disabled(tmp_path):
    c, db = await _make_client(tmp_path, voice_enabled=False)
    async with c:
        resp = await c.get("/pair/voice/qr", headers={"x-admin-token": "admin123"})
        assert resp.status_code == 400
    await db.close()
