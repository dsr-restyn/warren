"""E2E test fixtures — manages docker-compose lifecycle."""

import os
import subprocess
import time

import httpx
import pytest

WARREN_URL = os.environ.get("WARREN_E2E_URL", "http://localhost:14030")
COMPOSE_FILE = "tests/e2e/docker-compose.test.yml"
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _compose_cmd(*args: str) -> list[str]:
    """Build a docker compose command with the right -f flag."""
    cmd = ["docker", "compose", "-f", os.path.join(PROJECT_ROOT, COMPOSE_FILE)]
    cmd.extend(args)
    return cmd


def _wait_healthy(url: str, timeout: int = 60) -> bool:
    """Poll health endpoint until it responds 200."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{url}/health", timeout=2)
            if resp.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


@pytest.fixture(scope="session")
def compose_stack():
    """Start docker-compose stack for the test session, tear down after.

    If WARREN_E2E_URL is set, skip compose management (stack is external).
    """
    external = "WARREN_E2E_URL" in os.environ

    if not external:
        subprocess.run(_compose_cmd("up", "-d", "--build"), check=True, cwd=PROJECT_ROOT)

    if not _wait_healthy(WARREN_URL):
        if not external:
            subprocess.run(_compose_cmd("logs"), cwd=PROJECT_ROOT)
        pytest.fail("Warren did not become healthy within 60 seconds")

    yield WARREN_URL

    if not external:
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
