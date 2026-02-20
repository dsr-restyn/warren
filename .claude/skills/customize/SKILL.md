---
name: customize
description: Modify Warren to fit your needs. Add endpoints, change behavior, configure backends, extend the UI.
---

# Customize Warren

This skill handles any open-ended customization request. Understand the
request, plan changes, implement, test.

## Warren Architecture

Before making changes, understand the codebase:

- `server/src/warren/app.py` — FastAPI app factory, all endpoints, SSE streaming
- `server/src/warren/adapters/` — Backend adapter interface and implementations
  - `__init__.py` — BackendAdapter protocol, BackendMessage, BackendEvent types
  - `direct.py` — DirectAdapter (bare Claude CLI via subprocess)
  - `nanoclaw.py` — NanoClawAdapter stub (file-based IPC)
- `server/src/warren/claude_runner.py` — Claude CLI subprocess management
- `server/src/warren/config.py` — pydantic-settings (env) + YAML config
- `server/src/warren/db.py` — SQLite via aiosqlite
- `server/src/warren/lifecycle.py` — Background session lifecycle sweep
- `server/src/warren/auth.py` — QR pairing, device tokens
- `creation/` — R1 WebView UI (vanilla HTML/CSS/JS, 240x282 viewport)

## Process

1. **Understand** — Read the relevant source files. Check CLAUDE.md for
   conventions and extension points.
2. **Plan** — Describe what you'll change and why. List files to create/modify.
3. **Test first** — Write a failing test for the new behavior.
4. **Implement** — Write minimal code to make the test pass.
5. **Verify** — Run `cd server && uv run pytest tests/ -v` and
   `cd server && uv run ruff check src/ tests/`.
6. **Commit** — Small, focused commits.

## Common Customizations

### Add an API endpoint
1. Add route in `app.py` inside `create_app()`
2. Add test in `tests/test_app.py`
3. If it needs auth, use `Depends(require_auth)` or `Depends(require_admin)`

### Add a backend adapter
1. Create `server/src/warren/adapters/{name}.py` implementing `BackendAdapter`
2. Add tests in `tests/test_adapters.py`
3. Register in `create_adapter()` in `app.py`
4. Add config section to `backend_config` in config.yaml

### Modify R1 UI
1. Edit files in `creation/` (vanilla HTML/CSS/JS)
2. Viewport is 240x282 pixels — design for this exact size
3. Test in browser at that resolution

### Change config
1. Add pydantic model fields in `config.py`
2. Add tests in `tests/test_config.py`
3. Update CLAUDE.md if it's an extension point
