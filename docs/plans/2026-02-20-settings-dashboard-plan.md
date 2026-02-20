# Settings Dashboard Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a browser-accessible admin settings dashboard for editing commands and per-repo settings without SSH.

**Architecture:** Admin-gated SPA-style dashboard at `/settings`. Vanilla HTML/CSS/JS with fetch-based saves. New `save_repos()` helper mirrors existing `save_commands()`. Two new API endpoints: `GET /config` and `PUT /config/repos`. Admin cookie auth (same flow as `/admin` login).

**Tech Stack:** FastAPI, pydantic, PyYAML, vanilla HTML/CSS/JS

---

### Task 1: `save_repos()` helper

**Files:**
- Modify: `server/src/warren/config.py:59-66` (add `save_repos` next to `save_commands`)
- Test: `server/tests/test_config.py`

**Step 1: Write the failing test**

Add to `server/tests/test_config.py`:

```python
def test_save_repos_updates_model_and_prompt(tmp_path):
    """save_repos() updates repo model/prompt in YAML and preserves other fields."""
    from warren.config import save_repos

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {
            "my-project": {
                "path": "/home/user/project",
                "git_url": "git@github.com:user/project.git",
                "model": "",
                "append_system_prompt": "",
            },
            "other": {
                "path": "/tmp/other",
            },
        },
        "max_concurrent_sessions": 4,
        "commands": {"actions": [{"label": "TEST", "prompt": "run tests"}], "templates": []},
    }))

    save_repos(str(config_file), {
        "my-project": {"model": "opus", "append_system_prompt": "This is a web app."},
        "other": {"model": "haiku", "append_system_prompt": ""},
    })

    with open(config_file) as f:
        data = yaml.safe_load(f)

    # Repo settings updated
    assert data["repos"]["my-project"]["model"] == "opus"
    assert data["repos"]["my-project"]["append_system_prompt"] == "This is a web app."
    assert data["repos"]["other"]["model"] == "haiku"
    # path, git_url preserved
    assert data["repos"]["my-project"]["path"] == "/home/user/project"
    assert data["repos"]["my-project"]["git_url"] == "git@github.com:user/project.git"
    assert data["repos"]["other"]["path"] == "/tmp/other"
    # Other config fields preserved
    assert data["max_concurrent_sessions"] == 4
    assert data["commands"]["actions"][0]["label"] == "TEST"
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_config.py::test_save_repos_updates_model_and_prompt -v`
Expected: FAIL with `ImportError: cannot import name 'save_repos'`

**Step 3: Write minimal implementation**

Add to `server/src/warren/config.py` after `save_commands()`:

```python
def save_repos(path: str, repos: dict[str, dict[str, str]]) -> None:
    """Update model and append_system_prompt for repos in the YAML config file."""
    p = Path(path)
    with open(p) as f:
        data = yaml.safe_load(f) or {}
    existing = data.get("repos", {})
    for name, updates in repos.items():
        if name in existing:
            existing[name]["model"] = updates.get("model", "")
            existing[name]["append_system_prompt"] = updates.get("append_system_prompt", "")
    data["repos"] = existing
    with open(p, "w") as f:
        yaml.dump(data, f, default_flow_style=False)
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: add save_repos() helper for persisting repo settings"
```

---

### Task 2: `GET /config` and `PUT /config/repos` endpoints

**Files:**
- Modify: `server/src/warren/app.py:26` (add `save_repos` import)
- Modify: `server/src/warren/app.py:230-242` (add endpoints after existing `PUT /config/commands`)
- Test: `server/tests/test_app.py`

**Step 1: Write the failing tests**

Add to `server/tests/test_app.py`:

```python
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
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_app.py::TestConfigEndpoints -v`
Expected: FAIL (404 — endpoints don't exist yet)

**Step 3: Write minimal implementation**

In `server/src/warren/app.py`, update the import line:

```python
from warren.config import CommandsConfig, Settings, load_config, save_commands, save_repos
```

Add these endpoints after the existing `PUT /config/commands` block (after line 242):

```python
    @app.get("/config", dependencies=[Depends(require_admin)])
    async def get_config(request: Request):
        config = request.app.state.config
        return {
            "commands": {
                "actions": [
                    {"label": a.label, "prompt": a.prompt}
                    for a in config.commands.actions
                ],
                "templates": [
                    {"label": t.label, "prompt": t.prompt}
                    for t in config.commands.templates
                ],
            },
            "repos": {
                name: {
                    "model": repo.model,
                    "append_system_prompt": repo.append_system_prompt,
                }
                for name, repo in config.repos.items()
            },
        }

    @app.put("/config/repos", dependencies=[Depends(require_admin)])
    async def update_repos(request: Request):
        body = await request.json()
        config_path = request.app.state.settings.config
        save_repos(config_path, body)
        # Update in-memory config
        for name, updates in body.items():
            if name in request.app.state.config.repos:
                request.app.state.config.repos[name].model = updates.get("model", "")
                request.app.state.config.repos[name].append_system_prompt = updates.get("append_system_prompt", "")
        return {
            name: {
                "model": repo.model,
                "append_system_prompt": repo.append_system_prompt,
            }
            for name, repo in request.app.state.config.repos.items()
            if name in body
        }
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_app.py -v`
Expected: All PASS

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: add GET /config and PUT /config/repos admin endpoints"
```

---

### Task 3: Settings dashboard HTML page

**Files:**
- Create: `server/settings.html`
- Modify: `server/src/warren/app.py` (serve the settings page)

**Step 1: Create the settings page**

Create `server/settings.html`. This is a standalone SPA-style page with inline CSS/JS:

- Dark CRT theme matching Warren's aesthetic (green on black, monospace)
- On load: fetch `GET /config`, populate forms
- Commands section: editable list of actions (label + prompt), editable list of templates (label + prompt), add/delete buttons, save button → `PUT /config/commands`
- Repos section: per-repo model dropdown (empty/opus/sonnet/haiku) + system prompt textarea, save button → `PUT /config/repos`
- Auth: all fetches include credentials (cookie). If any fetch returns 403, redirect to `/admin`
- Success/error feedback inline (no alerts)

The full HTML content is provided at implementation time since it's a complete file. Key structure:

```html
<!DOCTYPE html>
<html>
<head>
  <title>Warren Settings</title>
  <style>/* CRT dark theme, form styles */</style>
</head>
<body>
  <h1>WARREN:// SETTINGS</h1>
  <section id="commands-section"><!-- actions + templates lists --></section>
  <section id="repos-section"><!-- per-repo model + prompt --></section>
  <script>/* fetch, render, save logic */</script>
</body>
</html>
```

**Step 2: Serve the settings page from app.py**

Add a route in `server/src/warren/app.py` that serves the HTML file with admin auth. Add after the `admin_login` endpoint:

```python
    @app.get("/settings", dependencies=[Depends(require_admin)])
    async def settings_page():
        settings_candidates = [
            Path("/app/server/settings.html"),
            Path(__file__).parent.parent.parent / "settings.html",
        ]
        for candidate in settings_candidates:
            if candidate.is_file():
                return HTMLResponse(content=candidate.read_text())
        raise HTTPException(status_code=404, detail="Settings page not found")
```

**Step 3: Update admin login redirect**

Currently `/admin/login` redirects to `/pair/qr`. We should keep that as default, but the settings page should handle its own auth check by trying `GET /config` and redirecting to `/admin` on 403. No change to the login endpoint needed — the settings JS handles the redirect.

**Step 4: Run all tests**

Run: `cd server && uv run pytest tests/ -v`
Expected: All PASS

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 6: Commit**

```bash
git add server/settings.html server/src/warren/app.py
git commit -m "feat: add settings dashboard page"
```

---

### Task 4: Final verification

**Step 1: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All PASS

**Step 2: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 3: Manual smoke test description**

1. Start server: `cd server && uv run python -m warren`
2. Open browser to `http://localhost:4030/settings` — should redirect to `/admin`
3. Enter admin token, should redirect to `/pair/qr` (existing behavior)
4. Navigate to `http://localhost:4030/settings` — should load dashboard with current config
5. Edit a command label, save — should show success
6. Edit a repo model, save — should show success
7. Reload page — changes should persist
