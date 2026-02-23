"""Tests for FastAPI endpoints."""

from unittest.mock import patch

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from warren.config import WorkflowConfig


@pytest.fixture
async def client(tmp_path):
    """Test client with in-memory DB and mock config."""
    from warren.adapters.nanoclaw import NanoClawAdapter
    from warren.app import create_app
    from warren.config import Settings, load_config
    from warren.db import Database

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test-repo": {
            "path": str(tmp_path),
            "model": "opus",
            "append_system_prompt": "test system prompt",
        }},
        "max_concurrent_sessions": 2,
        "commands": {
            "actions": [
                {"label": "RUN TESTS", "prompt": "run the test suite"},
            ],
            "templates": [
                {"label": "FIX BUG", "prompt": "fix the bug in {description}"},
            ],
        },
    }))

    settings = Settings(
        anthropic_api_key="sk-test",
        db=str(tmp_path / "test.db"),
        config=str(config_file),
        admin_token="test-admin",
        internal_secret="test-internal-secret",
    )
    app = create_app(settings)

    # Manually initialize state (ASGITransport doesn't trigger lifespan)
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
        yield c

    await db.close()


ADMIN_HEADERS = {"X-Admin-Token": "test-admin"}


class TestHealth:
    async def test_health_endpoint(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"


class TestAdminAuth:
    async def test_admin_rejects_no_credentials(self, client):
        resp = await client.get("/pair")
        assert resp.status_code == 403

    async def test_admin_accepts_header(self, client):
        resp = await client.get("/pair", headers=ADMIN_HEADERS)
        assert resp.status_code == 200

    async def test_admin_accepts_cookie(self, client):
        client.cookies.set("warren_admin", "test-admin")
        resp = await client.get("/pair")
        assert resp.status_code == 200

    async def test_admin_rejects_wrong_header(self, client):
        resp = await client.get("/pair", headers={"X-Admin-Token": "wrong"})
        assert resp.status_code == 403

    async def test_admin_login_sets_cookie(self, client):
        resp = await client.post(
            "/admin/login",
            data={"token": "test-admin"},
            follow_redirects=False,
        )
        assert resp.status_code == 303
        assert "warren_admin" in resp.cookies

    async def test_admin_login_rejects_wrong_token(self, client):
        resp = await client.post(
            "/admin/login",
            data={"token": "wrong"},
            follow_redirects=False,
        )
        assert resp.status_code == 403

    async def test_admin_page_returns_html(self, client):
        resp = await client.get("/admin")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]


class TestRepos:
    async def test_list_repos_requires_auth(self, client):
        resp = await client.get("/repos")
        assert resp.status_code == 401

    async def test_list_repos_with_auth(self, client):
        # Pair first
        pair_resp = await client.get("/pair", headers=ADMIN_HEADERS)
        assert pair_resp.status_code == 200
        token_data = pair_resp.json()

        confirm_resp = await client.post("/pair/confirm", json={
            "pairing_token": token_data["pairing_token"],
            "device_name": "test",
        })
        assert confirm_resp.status_code == 200
        device_token = confirm_resp.json()["device_token"]

        # Now list repos
        resp = await client.get(
            "/repos",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        assert resp.status_code == 200
        repos = resp.json()
        assert "test-repo" in repos


class TestPairing:
    async def test_pair_returns_token(self, client):
        resp = await client.get("/pair", headers=ADMIN_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert "pairing_token" in data

    async def test_confirm_pairing(self, client):
        pair_resp = await client.get("/pair", headers=ADMIN_HEADERS)
        token = pair_resp.json()["pairing_token"]

        resp = await client.post("/pair/confirm", json={
            "pairing_token": token,
            "device_name": "My R1",
        })
        assert resp.status_code == 200
        assert "device_token" in resp.json()

    async def test_confirm_invalid_token(self, client):
        resp = await client.post("/pair/confirm", json={
            "pairing_token": "bogus",
            "device_name": "R1",
        })
        assert resp.status_code == 401


class TestSessions:
    async def _auth_header(self, client) -> dict:
        """Helper: pair and return auth headers."""
        pair = await client.get("/pair", headers=ADMIN_HEADERS)
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_list_sessions_empty(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/sessions", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_create_session_unknown_repo_allowed(self, client):
        """NanoClaw backend allows unknown repos (managed externally)."""
        headers = await self._auth_header(client)
        resp = await client.post(
            "/sessions",
            json={"repo": "nonexistent", "message": "hello"},
            headers=headers,
        )
        assert resp.status_code == 200


class TestCommands:
    async def _auth_header(self, client) -> dict:
        pair = await client.get("/pair", headers=ADMIN_HEADERS)
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_commands_requires_auth(self, client):
        resp = await client.get("/commands")
        assert resp.status_code == 401

    async def test_commands_returns_actions_and_templates(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/commands", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["actions"]) == 1
        assert data["actions"][0]["label"] == "RUN TESTS"
        assert len(data["templates"]) == 1
        assert data["templates"][0]["label"] == "FIX BUG"

    async def test_commands_returns_workflows(self, client):
        app = client._transport.app
        app.state.config.workflows = {
            "deploy": WorkflowConfig(
                label="Deploy to prod",
                steps=["run tests", "deploy"],
                input="target environment",
            ),
        }
        headers = await self._auth_header(client)
        resp = await client.get("/commands", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "workflows" in data
        assert len(data["workflows"]) == 1
        wf = data["workflows"][0]
        assert wf["name"] == "deploy"
        assert wf["label"] == "Deploy to prod"
        assert wf["steps"] == ["run tests", "deploy"]
        assert wf["input"] == "target environment"


class TestUpdateCommands:
    async def _auth_header(self, client) -> dict:
        pair = await client.get("/pair", headers=ADMIN_HEADERS)
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_update_commands_requires_admin(self, client):
        resp = await client.put("/config/commands", json={
            "actions": [], "templates": [],
        })
        assert resp.status_code == 403

    async def test_update_commands_returns_new_values(self, client):
        resp = await client.put(
            "/config/commands",
            headers=ADMIN_HEADERS,
            json={
                "actions": [{"label": "DEPLOY", "prompt": "deploy to prod"}],
                "templates": [{"label": "REVIEW", "prompt": "review {pr}"}],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["actions"]) == 1
        assert data["actions"][0]["label"] == "DEPLOY"
        assert len(data["templates"]) == 1
        assert data["templates"][0]["label"] == "REVIEW"

    async def test_update_commands_round_trip(self, client):
        """PUT then GET reflects updated commands."""
        headers = await self._auth_header(client)

        # Update via admin endpoint
        await client.put(
            "/config/commands",
            headers=ADMIN_HEADERS,
            json={
                "actions": [{"label": "LINT", "prompt": "run linter"}],
                "templates": [],
            },
        )

        # Read back via authed GET
        resp = await client.get("/commands", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["actions"]) == 1
        assert data["actions"][0]["label"] == "LINT"
        assert data["templates"] == []


class TestHistory:
    async def _auth_header(self, client) -> dict:
        pair = await client.get("/pair", headers=ADMIN_HEADERS)
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_history_requires_auth(self, client):
        resp = await client.get("/history")
        assert resp.status_code == 401

    async def test_history_empty(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/history", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_history_returns_messages(self, client):
        headers = await self._auth_header(client)
        # Create a session (stores initial message)
        await client.post(
            "/sessions",
            json={"repo": "test-repo", "message": "hello world"},
            headers=headers,
        )
        resp = await client.get("/history", headers=headers)
        assert resp.status_code == 200
        messages = resp.json()
        assert len(messages) == 1
        assert messages[0]["content"] == "hello world"

    async def test_history_respects_limit(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/history?limit=5", headers=headers)
        assert resp.status_code == 200


ADMIN_HEADERS_FOR_AUTHED = {"X-Admin-Token": "test-admin"}


@pytest.fixture
async def authed_client(client):
    """Test client pre-authenticated with a device token."""
    pair = await client.get("/pair", headers=ADMIN_HEADERS_FOR_AUTHED)
    token = pair.json()["pairing_token"]
    confirm = await client.post("/pair/confirm", json={
        "pairing_token": token, "device_name": "test"
    })
    device_token = confirm.json()["device_token"]
    client.headers.update({"Authorization": f"Bearer {device_token}"})
    return client


class TestConfigEndpoints:
    async def test_get_config_requires_admin(self, client):
        resp = await client.get("/config")
        assert resp.status_code == 403

    async def test_get_config_returns_commands_and_repos(self, client):
        resp = await client.get("/config", headers=ADMIN_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        # Commands section
        assert "commands" in data
        assert len(data["commands"]["actions"]) == 1
        assert data["commands"]["actions"][0]["label"] == "RUN TESTS"
        # Repos section (model + prompt only, no path/git_url)
        assert "repos" in data
        assert "test-repo" in data["repos"]
        assert data["repos"]["test-repo"]["model"] == "opus"
        assert "path" not in data["repos"]["test-repo"]

    async def test_put_repos_requires_admin(self, client):
        resp = await client.put("/config/repos", json={
            "test-repo": {"model": "haiku", "append_system_prompt": ""},
        })
        assert resp.status_code == 403

    async def test_put_repos_updates_and_returns(self, client):
        resp = await client.put(
            "/config/repos",
            headers=ADMIN_HEADERS,
            json={
                "test-repo": {"model": "haiku", "append_system_prompt": "Updated prompt."},
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["test-repo"]["model"] == "haiku"
        assert data["test-repo"]["append_system_prompt"] == "Updated prompt."

    async def test_put_repos_round_trip(self, client):
        """PUT then GET reflects updated repo settings."""
        await client.put(
            "/config/repos",
            headers=ADMIN_HEADERS,
            json={
                "test-repo": {"model": "sonnet", "append_system_prompt": "New prompt."},
            },
        )
        resp = await client.get("/config", headers=ADMIN_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["repos"]["test-repo"]["model"] == "sonnet"
        assert data["repos"]["test-repo"]["append_system_prompt"] == "New prompt."


class TestInternalConfigEndpoints:
    """Tests for /internal/nanoclaw/config (requires x-internal-secret)."""

    INTERNAL_HEADERS = {"x-internal-secret": "test-internal-secret"}

    async def test_get_internal_config_requires_secret(self, client):
        resp = await client.get("/internal/nanoclaw/config")
        assert resp.status_code == 403

    async def test_get_internal_config(self, client):
        resp = await client.get("/internal/nanoclaw/config", headers=self.INTERNAL_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert "commands" in data
        assert "max_concurrent_sessions" in data
        assert data["max_concurrent_sessions"] == 2

    async def test_put_internal_config_updates_commands(self, client):
        resp = await client.put(
            "/internal/nanoclaw/config",
            json={
                "commands": {
                    "actions": [{"label": "STATUS", "prompt": "git status"}],
                    "templates": [],
                },
            },
            headers=self.INTERNAL_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["commands"]["actions"]) == 1
        assert data["commands"]["actions"][0]["label"] == "STATUS"

    async def test_put_internal_config_updates_settings(self, client):
        resp = await client.put(
            "/internal/nanoclaw/config",
            json={"idle_timeout_minutes": 30},
            headers=self.INTERNAL_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["idle_timeout_minutes"] == 30

    async def test_put_internal_config_persists_to_disk(self, client):
        import yaml

        await client.put(
            "/internal/nanoclaw/config",
            json={"max_concurrent_sessions": 8},
            headers=self.INTERNAL_HEADERS,
        )
        config_path = client._transport.app.state.settings.config
        with open(config_path) as f:
            on_disk = yaml.safe_load(f)
        assert on_disk["max_concurrent_sessions"] == 8

    async def test_put_internal_config_round_trip(self, client):
        await client.put(
            "/internal/nanoclaw/config",
            json={"idle_timeout_minutes": 99},
            headers=self.INTERNAL_HEADERS,
        )
        resp = await client.get("/internal/nanoclaw/config", headers=self.INTERNAL_HEADERS)
        assert resp.json()["idle_timeout_minutes"] == 99


class TestRepoConfig:
    async def test_create_session_passes_config_to_adapter(self, authed_client):
        """Session creation passes repo config via BackendMessage."""
        captured_messages = []

        async def mock_send(message):
            captured_messages.append(message)

        app = authed_client._transport.app
        with patch.object(app.state.adapter, "send", side_effect=mock_send):
            resp = await authed_client.post("/sessions", json={
                "repo": "test-repo",
                "message": "hello",
            })
            assert resp.status_code == 200

        assert len(captured_messages) == 1
        msg = captured_messages[0]
        assert msg.payload["model"] == "opus"
        assert "test system prompt" in msg.payload.get("append_system_prompt", "")
