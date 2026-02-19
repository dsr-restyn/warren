# Public Release Readiness Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Prepare Warren for open-source release — fix security blockers, clean up dev artifacts, unify admin auth, harden Docker/CI, and rewrite onboarding docs.

**Architecture:** No new features. This is a cleanup/hardening pass across the existing codebase. The biggest code change is replacing `require_admin`'s query-param auth with a cookie+header pattern and adding a minimal `/admin` HTML page. Everything else is config, docs, and file removals.

**Tech Stack:** Python 3.11, FastAPI, uvicorn, uv, Docker, GitHub Actions

---

### Task 1: Revoke Leaked API Key and Scrub Git History

This is the single most critical blocker. `.secret.wormhole` contains a live Anthropic API key and is tracked in git history (50 commits). We must revoke the key, remove the file from all git history, update `.gitignore`, and force-push.

**Files:**
- Delete: `.secret.wormhole` (from all git history)
- Modify: `.gitignore`

**Step 1: Revoke the API key**

Go to https://console.anthropic.com/settings/keys and revoke the key that starts with `sk-ant-api03-qC2btrPEI...`. Generate a new key to replace it. This is a manual step — do it before anything else.

**Step 2: Install git-filter-repo if not available**

Run: `which git-filter-repo || pip install git-filter-repo`
Expected: path to `git-filter-repo` or successful install

**Step 3: Remove `.secret.wormhole` from all git history**

Run (from repo root `/home/dakota/Work/github/dsr-restyn/warren`):
```bash
git filter-repo --path .secret.wormhole --invert-paths --force
```
Expected: Output showing rewriting of all 50 commits, file removed from every commit.

**Step 4: Update `.gitignore`**

Add these lines to the end of `.gitignore`:

```
# Secrets
.secret.*
*.wormhole
```

**Step 5: Verify the file is gone from history**

Run: `git log --all --diff-filter=A -- .secret.wormhole`
Expected: No output (file never existed in any commit)

**Step 6: Force-push to origin**

Run: `git remote add origin git@github.com:dsr-restyn/warren.git` (if filter-repo removed the remote)
Then: `git push --force origin main`
Expected: Successful push, all history rewritten on remote.

**Step 7: Commit `.gitignore` update**

```bash
git add .gitignore
git commit -m "chore: add secret file patterns to .gitignore"
git push origin main
```

---

### Task 2: Remove Dev Tooling Artifacts from Tracking

`.claude/settings.json`, `.entire/settings.json`, and `.entire/.gitignore` are tracked in git. These are developer-specific tooling configs that shouldn't be in a public repo.

**Files:**
- Modify: `.gitignore`
- Untrack: `.claude/settings.json`, `.entire/settings.json`, `.entire/.gitignore`

**Step 1: Add `.claude/` and `.entire/` to `.gitignore`**

Add these lines to `.gitignore` (after the existing `# IDE` section):

```
# Dev tooling
.claude/
.entire/
```

**Step 2: Remove from git index without deleting local files**

Run:
```bash
git rm --cached -r .claude/ .entire/
```
Expected: `rm '.claude/settings.json'`, `rm '.entire/.gitignore'`, `rm '.entire/settings.json'`

**Step 3: Verify files still exist locally but are untracked**

Run: `git status`
Expected: `.claude/` and `.entire/` files show as deleted (from index), `.gitignore` shows as modified. Local files still exist on disk.

**Step 4: Commit**

```bash
git add .gitignore
git commit -m "chore: remove dev tooling artifacts from tracking"
```

---

### Task 3: Unified Admin Auth — Cookie + Header

Currently `require_admin` in `server/src/warren/app.py:121-130` reads admin token from `?admin_token=` query param. Replace with: cookie (`warren_admin`) OR `X-Admin-Token` header. Add a `GET /admin` page that serves a simple HTML form to set the cookie. Add a `POST /admin/login` endpoint that validates the token and sets the cookie.

**Files:**
- Modify: `server/src/warren/app.py:121-130` (require_admin dependency)
- Modify: `server/src/warren/app.py` (add /admin and /admin/login endpoints)
- Modify: `server/tests/test_app.py` (update all tests using `?admin_token=`)
- Modify: `scripts/update-commands.sh` (switch from query param to header)

**Step 1: Write tests for the new admin auth pattern**

Add a new `TestAdminAuth` class to `server/tests/test_app.py`:

```python
class TestAdminAuth:
    async def test_admin_rejects_no_credentials(self, client):
        resp = await client.get("/pair")
        assert resp.status_code == 403

    async def test_admin_accepts_header(self, client):
        resp = await client.get(
            "/pair",
            headers={"X-Admin-Token": "test-admin"},
        )
        assert resp.status_code == 200

    async def test_admin_accepts_cookie(self, client):
        resp = await client.get(
            "/pair",
            cookies={"warren_admin": "test-admin"},
        )
        assert resp.status_code == 200

    async def test_admin_rejects_wrong_header(self, client):
        resp = await client.get(
            "/pair",
            headers={"X-Admin-Token": "wrong"},
        )
        assert resp.status_code == 403

    async def test_admin_login_sets_cookie(self, client):
        resp = await client.post(
            "/admin/login",
            data={"admin_token": "test-admin"},
        )
        assert resp.status_code == 200
        assert "warren_admin" in resp.cookies

    async def test_admin_login_rejects_wrong_token(self, client):
        resp = await client.post(
            "/admin/login",
            data={"admin_token": "wrong"},
        )
        assert resp.status_code == 403

    async def test_admin_page_returns_html(self, client):
        resp = await client.get("/admin")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_app.py::TestAdminAuth -v`
Expected: FAIL — tests reference new auth patterns that don't exist yet.

**Step 3: Update `require_admin` to check cookie and header**

In `server/src/warren/app.py`, replace the `require_admin` function (lines 121-130):

```python
    async def require_admin(request: Request):
        admin_token = request.app.state.settings.admin_token
        if not admin_token:
            raise HTTPException(
                status_code=503,
                detail="Pairing not configured (set WARREN_ADMIN_TOKEN)",
            )
        # Check X-Admin-Token header first, then cookie
        provided = request.headers.get("x-admin-token", "")
        if not provided:
            provided = request.cookies.get("warren_admin", "")
        if not provided or provided != admin_token:
            raise HTTPException(status_code=403, detail="Invalid admin token")
```

**Step 4: Add `/admin` page and `/admin/login` endpoints**

Add these endpoints in `server/src/warren/app.py` right after the `require_admin` definition, before `@app.get("/pair", ...)`:

```python
    @app.get("/admin")
    async def admin_page():
        html = """<!DOCTYPE html>
<html><head><title>Warren Admin</title>
<style>
body { font-family: monospace; background: #111; color: #0f0;
       display: flex; justify-content: center; align-items: center;
       min-height: 100vh; margin: 0; }
form { text-align: center; }
h1 { font-size: 1.2em; }
input { font-family: monospace; padding: 8px; margin: 8px 0;
        background: #222; color: #0f0; border: 1px solid #0f0; }
button { font-family: monospace; padding: 8px 16px; background: #0f0;
         color: #111; border: none; cursor: pointer; }
.error { color: #f00; }
</style></head>
<body><form method="POST" action="/admin/login">
<h1>WARREN://ADMIN</h1>
<div><input type="password" name="admin_token" placeholder="admin token" required></div>
<div><button type="submit">AUTHENTICATE</button></div>
</form></body></html>"""
        return Response(content=html, media_type="text/html")

    @app.post("/admin/login")
    async def admin_login(request: Request):
        admin_token = request.app.state.settings.admin_token
        if not admin_token:
            raise HTTPException(status_code=503, detail="Admin not configured")
        form = await request.form()
        provided = form.get("admin_token", "")
        if not provided or provided != admin_token:
            raise HTTPException(status_code=403, detail="Invalid admin token")
        response = Response(
            content="<html><body><script>window.location='/pair/qr'</script></body></html>",
            media_type="text/html",
        )
        response.set_cookie(
            key="warren_admin",
            value=admin_token,
            httponly=True,
            samesite="strict",
            max_age=86400,  # 24 hours
        )
        return response
```

**Step 5: Update existing tests to use header instead of query param**

In `server/tests/test_app.py`, do a find-and-replace across ALL test classes. Every occurrence of `?admin_token=test-admin` in a URL needs to change to an `X-Admin-Token` header instead.

Specifically, update `_auth_header` helpers and direct admin calls. Here are the patterns:

Replace all `await client.get("/pair?admin_token=test-admin")` with:
```python
await client.get("/pair", headers={"X-Admin-Token": "test-admin"})
```

Replace `await client.put("/config/commands?admin_token=test-admin", ...)` with:
```python
await client.put("/config/commands", headers={"X-Admin-Token": "test-admin"}, ...)
```

Replace `await client.put("/config/commands", json={"actions": [], "templates": []})` (the one testing 403 with no auth) — this one stays as-is (no token = should get 403).

Classes that need updating:
- `TestRepos.test_list_repos_with_auth` — line 68
- `TestPairing.test_pair_returns_token` — line 91
- `TestPairing.test_confirm_pairing` — line 97
- `TestSessions._auth_header` — line 118
- `TestCommands._auth_header` — line 144
- `TestUpdateCommands._auth_header` — line 169
- `TestUpdateCommands.test_update_commands_returns_new_values` — line 184-185
- `TestUpdateCommands.test_update_commands_round_trip` — line 203
- `TestHistory._auth_header` — line 222

**Step 6: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_app.py -v`
Expected: ALL tests pass including the new `TestAdminAuth` tests.

**Step 7: Update `scripts/update-commands.sh`**

Replace the curl line in `scripts/update-commands.sh` to use the header:

```bash
curl -s -X PUT "${BASE_URL}/config/commands" \
  -H 'Content-Type: application/json' \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  -d '{
    "actions": [
      {"label": "RUN TESTS", "prompt": "run the test suite"},
      {"label": "LINT", "prompt": "run the linter and fix any issues"},
      {"label": "DEPLOY", "prompt": "deploy to production"}
    ],
    "templates": [
      {"label": "FIX BUG", "prompt": "fix the bug in {description}"},
      {"label": "ADD FEATURE", "prompt": "implement {description}"},
      {"label": "REFACTOR", "prompt": "refactor {description}"}
    ]
  }' | python3 -m json.tool
```

**Step 8: Lint and full test**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest tests/ -v`
Expected: Lint clean, all tests pass.

**Step 9: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py scripts/update-commands.sh
git commit -m "feat: unified admin auth via cookie and X-Admin-Token header"
```

---

### Task 4: Startup Validation for ANTHROPIC_API_KEY

The server starts successfully even without `ANTHROPIC_API_KEY` in the environment. Claude subprocesses then silently fail with auth errors. Add a startup check that warns loudly.

**Files:**
- Modify: `server/src/warren/app.py:56-81` (lifespan function)

**Step 1: Write test**

Add to `server/tests/test_app.py`:

```python
class TestStartupValidation:
    async def test_health_warns_missing_api_key(self, client):
        """Health endpoint works even without API key (server still starts)."""
        resp = await client.get("/health")
        assert resp.status_code == 200
```

Note: We can't easily test that a warning is logged in the integration test without capturing log output, so we'll keep this simple — the validation is a `logger.warning()` at startup, not a hard failure (users might want to start the server for admin/config tasks before setting the key).

**Step 2: Add startup validation in lifespan**

In `server/src/warren/app.py`, inside the `lifespan` function, after `app.state.settings = settings` (line 63), add:

```python
        # Warn if ANTHROPIC_API_KEY is not set — Claude subprocesses will fail
        import os
        if not os.environ.get("ANTHROPIC_API_KEY"):
            logger.warning(
                "ANTHROPIC_API_KEY not set — Claude Code sessions will fail. "
                "Set this environment variable before creating sessions."
            )
```

**Step 3: Run tests**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests pass (warning fires but doesn't break anything).

**Step 4: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: warn at startup if ANTHROPIC_API_KEY not set"
```

---

### Task 5: Docker Hardening — .dockerignore, uv, reload fix

Three Docker/build changes: create `.dockerignore`, switch Dockerfile from pip to uv, and fix `reload=True` in `__main__.py`.

**Files:**
- Create: `.dockerignore`
- Modify: `server/Dockerfile`
- Modify: `server/src/warren/__main__.py`

**Step 1: Create `.dockerignore`**

Create `.dockerignore` in the repo root:

```
.git/
.venv/
.entire/
.claude/
.secret.*
*.wormhole
__pycache__/
*.pyc
*.pyo
.pytest_cache/
.ruff_cache/
*.egg-info/
dist/
build/
*.db
.env
docs/plans/
```

**Step 2: Fix `reload=True` in `__main__.py`**

Replace the contents of `server/src/warren/__main__.py`:

```python
"""Entry point: python -m warren"""

import os

import uvicorn

from warren.config import Settings


def main():
    settings = Settings()
    uvicorn.run(
        "warren.app:app",
        host=settings.host,
        port=settings.port,
        proxy_headers=True,
        forwarded_allow_ips="*",
        reload=os.environ.get("WARREN_DEV", "") == "1",
    )


if __name__ == "__main__":
    main()
```

**Step 3: Switch Dockerfile to uv**

Replace `server/Dockerfile` with:

```dockerfile
FROM python:3.11-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
    && cp /root/.local/bin/uv /usr/local/bin/uv

# Install Claude Code standalone binary (installs to /root/.local/bin)
# then copy to /usr/local/bin so non-root appuser can run it
RUN curl -fsSL https://claude.ai/install.sh | bash \
    && cp /root/.local/bin/claude /usr/local/bin/claude

# Install Entire CLI (installs to /root/.local/bin)
# then copy to /usr/local/bin so non-root appuser can run it
RUN curl -fsSL https://entire.io/install.sh | bash \
    && cp /root/.local/bin/entire /usr/local/bin/entire

# Add GitHub SSH host key
RUN mkdir -p /root/.ssh && ssh-keyscan github.com >> /root/.ssh/known_hosts

# Create non-root user
RUN useradd -m -s /bin/bash appuser
RUN mkdir -p /home/appuser/.ssh && cp /root/.ssh/known_hosts /home/appuser/.ssh/known_hosts && chown -R appuser:appuser /home/appuser/.ssh

WORKDIR /app

COPY server/pyproject.toml .
COPY server/uv.lock .
COPY server/src/ src/
COPY server/entrypoint.sh .
COPY creation/ creation/

RUN uv sync --no-dev --frozen

USER appuser

EXPOSE 4030

ENTRYPOINT ["./entrypoint.sh"]
```

Key changes from the original:
- Added uv install step
- Added `COPY server/uv.lock .` so `uv sync` can use the lockfile
- Replaced `pip install --no-cache-dir .` with `uv sync --no-dev --frozen`

**Step 4: Verify Docker build works**

Run: `docker build -f server/Dockerfile -t warren:test .`
Expected: Successful build.

**Step 5: Run tests (ensure __main__.py change didn't break anything)**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests pass.

**Step 6: Commit**

```bash
git add .dockerignore server/Dockerfile server/src/warren/__main__.py
git commit -m "chore: docker hardening — .dockerignore, uv, disable reload"
```

---

### Task 6: Gate STT Spike Behind Feature Flag

The PTT/MediaRecorder code in `creation/js/app.js` (lines 457-496) records audio but sends it nowhere. Gate it behind a `?stt=1` URL parameter so it doesn't confuse users. When the flag is absent, long-press does nothing.

**Files:**
- Modify: `creation/js/app.js:457-496`

**Step 1: Add feature flag check**

In `creation/js/app.js`, at the top of the IIFE (after line 12 `let sttRecorder = null;`), add:

```javascript
  const sttEnabled = new URLSearchParams(window.location.search).has("stt");
```

**Step 2: Gate the longPressStart handler**

Replace the `Hardware.bind("longPressStart", ...)` block (lines 457-488) with:

```javascript
  Hardware.bind("longPressStart", () => {
    if (currentView !== "chat" || !sttEnabled) return;

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      appendMsg("msg-error", "MediaDevices API not available");
      return;
    }

    navigator.mediaDevices.getUserMedia({ audio: true })
      .then((stream) => {
        appendMsg("msg-result", "MIC ACCESS GRANTED");
        const recorder = new MediaRecorder(stream);
        const chunks = [];
        recorder.ondataavailable = (e) => chunks.push(e.data);
        recorder.onstop = () => {
          stream.getTracks().forEach((t) => t.stop());
          const blob = new Blob(chunks, { type: recorder.mimeType });
          appendMsg("msg-tool", "Recorded " + Math.round(blob.size / 1024) + "KB audio");
          // TODO: send to /transcribe when endpoint exists
        };
        recorder.start();
        pttIndicator.classList.remove("hidden");
        sttRecorder = recorder;
      })
      .catch((err) => {
        appendMsg("msg-error", "MIC DENIED: " + err.message);
      });
  });
```

The only change is the added `|| !sttEnabled` check on line 1.

**Step 3: Test manually**

Open `creation/index.html` in a browser:
- Without `?stt=1`: long-press should do nothing.
- With `?stt=1`: long-press should attempt mic access as before.

**Step 4: Commit**

```bash
git add creation/js/app.js
git commit -m "chore: gate STT spike behind ?stt=1 feature flag"
```

---

### Task 7: Complete `config.yaml.example`

The current example is missing the `commands` section and has no inline comments.

**Files:**
- Modify: `server/config.yaml.example`

**Step 1: Rewrite `server/config.yaml.example`**

```yaml
# Warren configuration
# Copy to config.yaml and edit for your setup.

# Repositories that Warren can access.
# Each repo needs a local path. git_url is optional (used for auto-clone on container start).
repos:
  my-project:
    path: /home/user/projects/my-project
    git_url: git@github.com:user/my-project.git

# Command palette entries shown in the R1 UI.
# Actions send their prompt immediately. Templates prompt for user input.
commands:
  actions:
    - label: RUN TESTS
      prompt: run the test suite
    - label: LINT
      prompt: run the linter and fix any issues
  templates:
    - label: FIX BUG
      prompt: "fix the bug in {description}"
    - label: ADD FEATURE
      prompt: "implement {description}"

# Session limits
max_concurrent_sessions: 4

# Lifecycle timeouts (sessions auto-transition: active -> idle -> suspended -> terminated)
idle_timeout_minutes: 10
suspend_timeout_hours: 2
cleanup_days: 7
```

**Step 2: Commit**

```bash
git add server/config.yaml.example
git commit -m "docs: expand config.yaml.example with commands and comments"
```

---

### Task 8: Delete `docs/plans/` Private Artifacts

The `docs/plans/` directory contains AI session artifacts with private context (domain names, personal project names). Delete all files. The design doc for this plan will also be deleted (it served its purpose).

**Files:**
- Delete: all files in `docs/plans/`

**Step 1: Delete all plan files**

Run:
```bash
git rm docs/plans/*.md
rmdir docs/plans
```

**Step 2: Verify**

Run: `git status`
Expected: All plan files staged for deletion.

**Step 3: Commit**

```bash
git commit -m "chore: remove internal planning docs before public release"
```

---

### Task 9: Rewrite README

The current README has gaps for self-hosters. Rewrite with complete setup instructions for both Docker and bare-metal, full env var table, clear pairing flow, and experimental features note.

**Files:**
- Modify: `README.md`

**Step 1: Write the new README**

```markdown
# Warren

Talk to [Claude Code](https://docs.anthropic.com/en/docs/claude-code) from a [Rabbit R1](https://www.rabbit.tech/).

Warren bridges the R1's WebView to Claude Code CLI sessions over HTTPS. A FastAPI server manages Claude Code subprocesses. An R1 Creation provides the 240x282 terminal UI.

```
R1 Creation (240x282 WebView)
         |
         |  HTTPS (fetch + SSE)
         v
Warren Server (FastAPI)
+-- Claude Code subprocess pool
+-- SQLite (sessions, device tokens)
+-- config.yaml (repos, commands)
```

## Prerequisites

- [Anthropic API key](https://console.anthropic.com/)
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed on the server
- A Rabbit R1 (or any browser for testing)

## Setup

### Option A: Docker (recommended)

```bash
git clone https://github.com/dsr-restyn/warren.git
cd warren

# Configure
cp server/config.yaml.example server/config.yaml
# Edit config.yaml — add your repo paths and git URLs

# Set environment variables
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_ADMIN_TOKEN=$(openssl rand -hex 16)

# Run
docker compose up
```

The compose file mounts repo directories, SSH keys, and git config into the container. Edit `docker-compose.yml` to match your host paths.

### Option B: Bare metal

```bash
git clone https://github.com/dsr-restyn/warren.git
cd warren/server

# Install dependencies (requires Python 3.11+ and uv)
uv sync

# Configure
cp config.yaml.example config.yaml
# Edit config.yaml — add your repo paths

# Set environment variables
export ANTHROPIC_API_KEY=sk-ant-...
export WARREN_ADMIN_TOKEN=$(openssl rand -hex 16)
export WARREN_CONFIG=config.yaml

# Run
uv run python -m warren
# Listening on :4030
```

You'll need HTTPS for the R1 WebView. Use a reverse proxy (nginx, Caddy, Traefik) to terminate TLS.

### Pairing your R1

1. Open `https://your-server/admin` in a browser
2. Enter your admin token to authenticate
3. Navigate to `/install/qr` — scan the QR code with your R1
4. The QR code contains a Creation install URL with an embedded device token
5. On the R1, the Creation loads in the WebView and connects to your server

## Usage

From the R1 (or any browser at `https://your-server/creation/`):

- **New session** — pick a repo, name the session, send an opening prompt
- **Chat** — messages stream back in real time via SSE
- **Command palette** — tap [CMD] for quick actions, templates, and recent prompts
- **Swipe to delete** — swipe left on a session to remove it

Sessions transition automatically: `active -> idle -> suspended -> terminated` based on timeouts in `config.yaml`.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | *(required)* | Your Anthropic API key for Claude Code |
| `WARREN_ADMIN_TOKEN` | *(required)* | Token for admin operations (pairing, config) |
| `WARREN_CONFIG` | `config.yaml` | Path to YAML config file |
| `WARREN_DB` | `warren.db` | Path to SQLite database |
| `WARREN_HOST` | `0.0.0.0` | Server bind address |
| `WARREN_PORT` | `4030` | Server port |
| `WARREN_CLAUDE_BIN` | `claude` | Path to Claude Code CLI binary |

## Configuration

See `server/config.yaml.example` for all options with comments.

## Development

```bash
cd server
uv sync --extra dev
uv run ruff check src/ tests/   # Lint
uv run pytest tests/ -v         # Test
WARREN_DEV=1 uv run python -m warren  # Run with hot reload
```

## Architecture

| File | Purpose |
|------|---------|
| `server/src/warren/app.py` | FastAPI app, endpoints, SSE streaming |
| `server/src/warren/claude_runner.py` | Claude CLI subprocess manager |
| `server/src/warren/lifecycle.py` | Background session lifecycle sweep |
| `server/src/warren/auth.py` | QR pairing, device tokens |
| `server/src/warren/db.py` | SQLite (sessions, tokens, messages) |
| `server/src/warren/config.py` | pydantic-settings + YAML config |
| `creation/` | R1 WebView UI (vanilla HTML/CSS/JS) |

## Experimental

**Speech-to-text (STT):** Long-press the R1 side button to record audio. This feature is in development — enable it by adding `?stt=1` to the Creation URL. Currently records audio but does not transcribe.

## License

MIT
```

**Step 2: Commit**

```bash
git add README.md
git commit -m "docs: rewrite README for public self-hosting"
```

---

### Task 10: Add CONTRIBUTING.md

Brief guide for contributors: how to set up, test, lint, and submit PRs.

**Files:**
- Create: `CONTRIBUTING.md`

**Step 1: Write `CONTRIBUTING.md`**

```markdown
# Contributing to Warren

## Setup

```bash
cd server
uv sync --extra dev
```

## Testing

```bash
uv run pytest tests/ -v
```

## Linting

```bash
uv run ruff check src/ tests/
uv run ruff check --fix src/ tests/  # auto-fix
```

## Code Style

- Python: ruff with default rules (E, F, I, W), 100 char line length
- Frontend: vanilla JS, no build tools, no dependencies
- Tests: pytest + pytest-asyncio, async by default

## Pull Requests

1. Fork and create a feature branch
2. Add tests for new functionality
3. Ensure `ruff check` and `pytest` pass
4. Open a PR with a description of what changed and why
```

**Step 2: Commit**

```bash
git add CONTRIBUTING.md
git commit -m "docs: add CONTRIBUTING.md"
```

---

### Task 11: CI Improvements — Pin Python, Docker Build Test

Pin Python 3.11 in CI and add a job that verifies the Docker image builds.

**Files:**
- Modify: `.github/workflows/ci.yml`

**Step 1: Rewrite `.github/workflows/ci.yml`**

```yaml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - uses: astral-sh/setup-uv@v4
      - run: cd server && uv sync --extra dev
      - run: cd server && uv run ruff check src/ tests/
      - run: cd server && uv run pytest tests/ -v

  docker:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: docker build -f server/Dockerfile -t warren:ci .
```

**Step 2: Verify locally**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest tests/ -v`
Expected: All clean.

**Step 3: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: pin Python 3.11, add Docker build test"
```

---

### Task 12: Final Verification

Run the full test suite, lint, and Docker build to make sure everything works together.

**Step 1: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: No errors.

**Step 2: Tests**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests pass.

**Step 3: Docker build**

Run: `docker build -f server/Dockerfile -t warren:test .`
Expected: Successful build.

**Step 4: Review git log**

Run: `git log --oneline`
Expected: Clean commit history with descriptive messages. No references to private domains or API keys.

**Step 5: Review tracked files**

Run: `git ls-files | grep -E '(secret|wormhole|\.claude|\.entire)'`
Expected: No output (none of these are tracked).

**Step 6: Push**

```bash
git push origin main
```
