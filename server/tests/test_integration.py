"""End-to-end integration test: full flow with mocked Claude runner."""

from unittest.mock import patch

import pytest
import yaml
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def client(tmp_path):
    """Fully wired test client."""
    from warren.app import create_app
    from warren.claude_runner import ClaudeRunner
    from warren.config import Settings, load_config
    from warren.db import Database

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test-repo": {"path": str(tmp_path)}},
        "max_concurrent_sessions": 2,
    }))

    settings = Settings(
        anthropic_api_key="sk-test",
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
    )
    app = create_app(settings)

    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    app.state.db = db
    app.state.config = load_config(str(config_file))
    app.state.settings = settings
    app.state.runner = ClaudeRunner(claude_bin="claude", max_concurrent=2)
    app.state.event_queues = {}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c

    await db.close()


async def _pair(client) -> dict:
    """Helper: complete pairing flow and return auth headers."""
    pair_resp = await client.get("/pair", headers={"X-Admin-Token": "test-admin"})
    assert pair_resp.status_code == 200
    token = pair_resp.json()["pairing_token"]

    confirm_resp = await client.post("/pair/confirm", json={
        "pairing_token": token,
        "device_name": "Integration Test R1",
    })
    assert confirm_resp.status_code == 200
    device_token = confirm_resp.json()["device_token"]
    return {"Authorization": f"Bearer {device_token}"}


class TestFullFlow:
    """Complete integration: pair -> repos -> create session -> list -> send msg -> terminate."""

    async def test_full_lifecycle(self, client):
        # 1. Pair device
        headers = await _pair(client)

        # 2. List repos
        repos_resp = await client.get("/repos", headers=headers)
        assert repos_resp.status_code == 200
        repos = repos_resp.json()
        assert "test-repo" in repos

        # 3. Create session (mocked runner)
        async def mock_run_create(*args, **kwargs):
            yield {"type": "status", "state": "working"}
            yield {"type": "text", "content": "Hello! I can see the project."}
            yield {"type": "tool", "action": "Read", "file": "README.md", "cmd": None}
            yield {
                "type": "result", "session_id": "integration-session-1",
                "summary": "Read the project",
            }
            yield {"type": "status", "state": "waiting"}

        with patch("warren.app.ClaudeRunner.run", side_effect=mock_run_create):
            create_resp = await client.post("/sessions", json={
                "repo": "test-repo",
                "message": "What is this project?",
                "name": "Integration Test",
            }, headers=headers)
            assert create_resp.status_code == 200
            session_data = create_resp.json()
            assert "session_id" in session_data
            session_id = session_data["session_id"]

        # 4. Verify session appears in list
        list_resp = await client.get("/sessions", headers=headers)
        assert list_resp.status_code == 200
        sessions = list_resp.json()
        assert len(sessions) == 1
        assert sessions[0]["name"] == "Integration Test"
        assert sessions[0]["repo"] == "test-repo"

        # 5. Send follow-up message (mocked runner)
        async def mock_run_msg(*args, **kwargs):
            yield {"type": "status", "state": "working"}
            yield {"type": "text", "content": "I've added the tests."}
            yield {"type": "result", "session_id": session_id, "summary": "Tests added"}
            yield {"type": "status", "state": "waiting"}

        with patch("warren.app.ClaudeRunner.run", side_effect=mock_run_msg):
            msg_resp = await client.post(f"/sessions/{session_id}/msg", json={
                "message": "Add some tests",
            }, headers=headers)
            assert msg_resp.status_code == 200
            assert msg_resp.json()["status"] == "streaming"

        # 6. Verify SSE stream endpoint exists for this session
        stream_resp = await client.get(f"/sessions/{session_id}/stream", headers=headers)
        assert stream_resp.status_code == 200

        # 7. Terminate session
        del_resp = await client.delete(f"/sessions/{session_id}", headers=headers)
        assert del_resp.status_code == 200
        assert del_resp.json()["status"] == "terminated"

        # 8. Verify session no longer in active list
        list_resp2 = await client.get("/sessions", headers=headers)
        assert list_resp2.status_code == 200
        assert len(list_resp2.json()) == 0


class TestAuthGuard:
    """Verify all protected endpoints reject unauthenticated requests."""

    async def test_unauthenticated_rejected(self, client):
        endpoints = [
            ("GET", "/repos"),
            ("GET", "/sessions"),
            ("POST", "/sessions"),
            ("DELETE", "/sessions/fake-id"),
        ]
        for method, path in endpoints:
            resp = await client.request(method, path)
            assert resp.status_code == 401, f"{method} {path} should require auth"

    async def test_invalid_token_rejected(self, client):
        headers = {"Authorization": "Bearer invalid-token-xyz"}
        resp = await client.get("/repos", headers=headers)
        assert resp.status_code == 401


class TestPairingEdgeCases:
    async def test_double_consume_fails(self, client):
        pair_resp = await client.get("/pair", headers={"X-Admin-Token": "test-admin"})
        token = pair_resp.json()["pairing_token"]

        # First use succeeds
        resp1 = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "R1",
        })
        assert resp1.status_code == 200

        # Second use fails
        resp2 = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "R1 again",
        })
        assert resp2.status_code == 401
