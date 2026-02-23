"""E2E test fixtures — manages docker-compose lifecycle."""

import os
import subprocess
import time

import httpx
import pytest

WARREN_URL = os.environ.get("WARREN_E2E_URL", "http://localhost:14030")
COMPOSE_FILES = [
    "docker-compose.yml",
    "tests/e2e/docker-compose.test.yml",
]
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _compose_cmd(*args: str) -> list[str]:
    """Build a docker compose command with the right -f flags."""
    cmd = ["docker", "compose"]
    for f in COMPOSE_FILES:
        cmd.extend(["-f", os.path.join(PROJECT_ROOT, f)])
    cmd.extend(args)
    return cmd


@pytest.fixture(scope="session")
def compose_stack():
    """Start docker-compose stack for the test session, tear down after."""
    subprocess.run(_compose_cmd("build"), check=True, cwd=PROJECT_ROOT)
    subprocess.run(
        _compose_cmd("up", "-d", "--wait"),
        check=True,
        cwd=PROJECT_ROOT,
    )

    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{WARREN_URL}/health", timeout=2)
            if resp.status_code == 200:
                break
        except httpx.ConnectError:
            pass
        time.sleep(1)
    else:
        subprocess.run(_compose_cmd("logs"), cwd=PROJECT_ROOT)
        pytest.fail("Warren did not become healthy within 60 seconds")

    yield WARREN_URL

    subprocess.run(_compose_cmd("down", "-v"), cwd=PROJECT_ROOT)


@pytest.fixture
def warren_url(compose_stack) -> str:
    """Return the Warren base URL."""
    return compose_stack


@pytest.fixture
def admin_headers() -> dict:
    """Admin auth headers for test endpoints."""
    return {"X-Admin-Token": "test-admin-token"}


@pytest.fixture
def device_token(warren_url, admin_headers) -> str:
    """Create a device token via pairing flow."""
    resp = httpx.get(f"{warren_url}/pair", headers=admin_headers)
    assert resp.status_code == 200
    pairing_token = resp.json()["pairing_token"]

    resp = httpx.post(
        f"{warren_url}/pair/confirm",
        json={"pairing_token": pairing_token, "device_name": "e2e-test"},
    )
    assert resp.status_code == 200
    return resp.json()["device_token"]


@pytest.fixture
def auth_headers(device_token) -> dict:
    """Device auth headers."""
    return {"Authorization": f"Bearer {device_token}"}
