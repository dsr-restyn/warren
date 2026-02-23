"""E2E tests for R1 Creation UI at 240x282 viewport."""

import re

import pytest
from playwright.sync_api import Page, expect


@pytest.fixture
def r1_page(page: Page, warren_url, device_token) -> Page:
    """Navigate to Creation UI at R1 viewport size."""
    page.set_viewport_size({"width": 240, "height": 282})
    page.goto(f"{warren_url}/creation/?token={device_token}")
    return page


class TestCreationLoads:
    def test_session_list_renders(self, r1_page):
        """Creation UI loads and shows session list or empty state."""
        expect(r1_page.locator("#view-sessions")).to_be_visible()
        r1_page.wait_for_selector("#session-list", timeout=5000)

    def test_connection_dot_green(self, r1_page):
        """Connection indicator turns green when server is reachable."""
        dot = r1_page.locator("#connection-dot")
        expect(dot).to_have_class(re.compile(r"dot-green"))

    def test_viewport_is_240x282(self, r1_page):
        """Verify viewport matches R1 dimensions."""
        size = r1_page.viewport_size
        assert size["width"] == 240
        assert size["height"] == 282


class TestMonitorView:
    def test_monitor_loads(self, r1_page):
        """Clicking MON button shows the monitor view."""
        r1_page.click("#btn-monitor")
        expect(r1_page.locator("#view-monitor")).to_have_class(re.compile(r"active"))
        expect(r1_page.locator("#monitor-health")).to_be_visible()

    def test_monitor_shows_health(self, r1_page):
        """Monitor view shows health status after refresh."""
        r1_page.click("#btn-monitor")
        r1_page.click("#btn-monitor-refresh")
        r1_page.wait_for_timeout(1000)
        health = r1_page.locator("#monitor-health")
        expect(health).to_contain_text("warren")
