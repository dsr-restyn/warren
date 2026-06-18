# Remove NanoClaw Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove all NanoClaw-specific code, config, tests, the git submodule, and docs from Warren, leaving a clean WebSocket-proxy + Orca backend architecture.

**Architecture:** Warren keeps two backends selected by `settings.backend`: `websocket` (default, `AgentWebSocketAdapter`) and `orca` (`OrcaAdapter`). The `nanoclaw` branch, file-IPC transport, read-only SQLite monitoring, and HTTP callback/typing endpoints are deleted. Endpoints the R1 frontend still calls (`/monitor/tasks`, pause/resume) are kept as safe no-ops so the UI does not 404.

**Tech Stack:** Python 3, FastAPI, pytest, ruff, uv. Work happens in the worktree `/home/dakota/Work/github/dsr-restyn/warren` on branch `feature/decouple-and-orca-proxy`.

## Global Constraints

- All commands run from `/home/dakota/Work/github/dsr-restyn/warren` (the PR-branch worktree), not the refactor worktree.
- Lint: `cd server && uv run ruff check src/ tests/` must pass before every commit.
- Tests: `cd server && uv run pytest -q` must pass (green) at the end of every task — the suite never goes red between commits.
- Keep `settings.internal_secret` (used by `AgentWebSocketAdapter` auth) and `settings.backend`. Remove only nanoclaw-specific fields.
- Keep the three frontend-facing monitor endpoints reachable (return empty/no-op), since `creation/js/api.js:135-143` calls them.
- One commit per task. Commit message trailer: `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`.
- Do NOT touch the Orca adapter or the WebSocket adapter logic (out of scope; separate review).

---

### Task 1: Remove NanoClaw internal HTTP endpoints + `require_internal`

Removes the inbound callback/typing/config endpoints NanoClaw used, and the auth dependency that only guarded them.

**Files:**
- Modify: `server/src/warren/app.py` — delete `require_internal` (~740-749), `/internal/nanoclaw/config` GET+PUT (~751-781), `/internal/nanoclaw/callback` (~783-839), `/internal/nanoclaw/typing` (~841-850)
- Modify: `server/tests/test_app.py` — delete `class TestInternalConfigEndpoints` (~409-472)
- Delete: `server/tests/test_nanoclaw_callback.py`

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces: removes `require_internal` symbol — no later task may reference it.

- [ ] **Step 1: Delete the four nanoclaw internal endpoints and `require_internal` from `app.py`**

Remove the `async def require_internal(...)` dependency and all four route handlers decorated with `dependencies=[Depends(require_internal)]` (`/internal/nanoclaw/config` GET, `/internal/nanoclaw/config` PUT, `/internal/nanoclaw/callback`, `/internal/nanoclaw/typing`). Leave the `/api/agent/ws` and voice WebSocket routes that follow intact.

- [ ] **Step 2: Delete the callback test file**

```bash
git rm server/tests/test_nanoclaw_callback.py
```

- [ ] **Step 3: Remove `TestInternalConfigEndpoints` from `test_app.py`**

Delete the whole class (docstring `"Tests for /internal/nanoclaw/config (requires x-internal-secret)."`).

- [ ] **Step 4: Verify the import for `secrets` is still needed**

Run: `cd server && grep -n "secrets\." src/warren/app.py`
Expected: still used by `require_admin`/token compare. If zero hits, remove `import secrets`.

- [ ] **Step 5: Lint + test**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest -q`
Expected: PASS, no collection errors.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "refactor: remove nanoclaw internal callback/config/typing endpoints"
```

---

### Task 2: Remove the NanoClaw adapter and swap test fixtures to WebSocket

The largest task: deletes the adapter, its `create_adapter` branch and lifespan warning, and repoints every test fixture that instantiated `NanoClawAdapter` to `AgentWebSocketAdapter`.

**Files:**
- Modify: `server/src/warren/app.py` — remove nanoclaw branch in `create_adapter` (~73-77) and the `if settings.backend == "nanoclaw":` API-key warning block in lifespan (~136-145)
- Delete: `server/src/warren/adapters/nanoclaw.py`
- Modify: `server/tests/test_adapters.py` — delete `class TestNanoClawAdapter` (~34-110)
- Modify: `server/tests/test_app.py`, `test_integration.py`, `test_streaming.py`, `test_voice.py`, `test_voice_integration.py`, `test_voice_pairing.py` — replace `NanoClawAdapter` fixtures with `AgentWebSocketAdapter`

**Interfaces:**
- Consumes: `AgentWebSocketAdapter(internal_secret="", admin_token="")` from `warren.adapters.websocket` — constructor takes no IPC dir, `start()`/`stop()` are no-ops, `send()` queues an error event if no agent connected (safe for tests that only check session/DB behavior).
- Produces: `create_adapter` now returns only `OrcaAdapter` or `AgentWebSocketAdapter`.

- [ ] **Step 1: Remove the nanoclaw branch from `create_adapter` in `app.py`**

Delete the `if settings.backend == "nanoclaw": ...` block so the function starts at `if settings.backend == "orca":` then `else:` → websocket. (Leave the orca/else branches unchanged.)

- [ ] **Step 2: Remove the nanoclaw API-key warning in lifespan**

Delete the `if settings.backend == "nanoclaw":` block (lines ~136-145) that warns about `ANTHROPIC_API_KEY`/`CLAUDE_CODE_OAUTH_TOKEN`.

- [ ] **Step 3: Delete the adapter file**

```bash
git rm server/src/warren/adapters/nanoclaw.py
```

- [ ] **Step 4: Delete `TestNanoClawAdapter` from `test_adapters.py`**

Remove the entire class; keep the generic `BackendMessage`/`BackendEvent` tests.

- [ ] **Step 5: Repoint test fixtures**

In each of `test_app.py`, `test_integration.py`, `test_streaming.py`, `test_voice.py` (two fixtures), `test_voice_integration.py`, `test_voice_pairing.py`, replace the pattern:

```python
from warren.adapters.nanoclaw import NanoClawAdapter
...
adapter = NanoClawAdapter(ipc_dir=str(tmp_path / "ipc"))
await adapter.start()
```

with:

```python
from warren.adapters.websocket import AgentWebSocketAdapter
...
adapter = AgentWebSocketAdapter()
await adapter.start()
```

For `test_voice_integration.py`, keep the `adapter.send = AsyncMock()` line (still valid). Update any docstring/comment mentioning "NanoClaw backend".

- [ ] **Step 6: Lint + test**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest -q`
Expected: PASS. Watch for any test asserting IPC-file side effects — those belonged to the deleted `TestNanoClawAdapter` and should already be gone.

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "refactor: remove NanoClawAdapter, default to websocket backend in tests"
```

---

### Task 3: Strip NanoClaw monitoring; keep frontend endpoints as no-ops

Removes the SQLite reader and the nanoclaw health/task internals, but preserves the three endpoints the R1 UI calls.

**Files:**
- Modify: `server/src/warren/app.py` — remove nanoclaw block in `/monitor/health` (~632-641); simplify `/monitor/tasks` to return `{"tasks": []}`; make pause/resume no-ops; remove `_nanoclaw_paths` (~56-68) once its last caller is gone
- Delete: `server/src/warren/nanoclaw_db.py`
- Delete: `server/tests/test_nanoclaw_db.py`
- Modify: `server/tests/test_monitor.py` — rename `test_returns_empty_when_no_nanoclaw` → `test_returns_empty_tasks` (~100-113)

**Interfaces:**
- Consumes: nothing new.
- Produces: `_nanoclaw_paths` no longer exists — no later task may reference it.

- [ ] **Step 1: Remove the nanoclaw branch in `/monitor/health`**

Delete the `if settings.backend == "nanoclaw":` block that checks `os.path.exists(db_path)`. Keep the orca and websocket health branches.

- [ ] **Step 2: Simplify `/monitor/tasks`**

Replace the body with a backend-agnostic stub (frontend `getTasks()` still calls this):

```python
    @app.get("/monitor/tasks")
    async def monitor_tasks(
        request: Request,
        _token: str = Depends(require_auth),
    ):
        # Live task monitoring was nanoclaw-specific; no tasks on websocket/orca.
        return {"tasks": []}
```

- [ ] **Step 3: Make pause/resume no-ops (keep the routes — frontend calls them)**

```python
    @app.post("/monitor/tasks/{task_id}/pause")
    async def pause_task(task_id: str, _token: str = Depends(require_auth)):
        return {"status": "ignored", "reason": "Task control not supported on this backend"}

    @app.post("/monitor/tasks/{task_id}/resume")
    async def resume_task(task_id: str, _token: str = Depends(require_auth)):
        return {"status": "ignored", "reason": "Task control not supported on this backend"}
```

- [ ] **Step 4: Remove `_nanoclaw_paths` from `app.py`**

Confirm no remaining callers, then delete the function:

Run: `cd server && grep -n "_nanoclaw_paths" src/warren/app.py`
Expected: zero hits after Steps 1-3 → delete the `def _nanoclaw_paths(...)` definition.

- [ ] **Step 5: Delete the SQLite reader and its test**

```bash
git rm server/src/warren/nanoclaw_db.py server/tests/test_nanoclaw_db.py
```

- [ ] **Step 6: Rename the monitor test**

In `test_monitor.py`, rename `test_returns_empty_when_no_nanoclaw` to `test_returns_empty_tasks` and drop any nanoclaw wording. The assertion `data["tasks"] == []` stays valid.

- [ ] **Step 7: Lint + test**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest -q`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add -A && git commit -m "refactor: drop nanoclaw monitoring, keep frontend task endpoints as no-ops"
```

---

### Task 4: Delete the IPC module

By now `ipc.py` has no importers (adapter gone in Task 2, pause/resume no-ops in Task 3).

**Files:**
- Delete: `server/src/warren/ipc.py`
- Delete: `server/tests/test_ipc.py`

- [ ] **Step 1: Confirm no importers remain**

Run: `cd server && grep -rn "from warren.ipc\|import ipc\|write_ipc" src/ tests/`
Expected: zero hits. If any remain, stop and fix the referencing task first.

- [ ] **Step 2: Delete the files**

```bash
git rm server/src/warren/ipc.py server/tests/test_ipc.py
```

- [ ] **Step 3: Lint + test**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest -q`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add -A && git commit -m "refactor: remove file-IPC module (nanoclaw-only)"
```

---

### Task 5: Clean up config fields

Removes nanoclaw-only settings; keeps `internal_secret` and `backend`.

**Files:**
- Modify: `server/src/warren/config.py` — remove `backend_config` (~50), `nanoclaw_db` (~65), `nanoclaw_ipc_dir` (~66)
- Modify: `server/tests/test_config.py` — delete `test_config_with_backend_config` and `test_config_without_backend_config` (~194-220)

**Interfaces:**
- Consumes: nothing.
- Produces: `Settings` no longer has `nanoclaw_db`/`nanoclaw_ipc_dir`; `WarrenConfig` no longer has `backend_config`.

- [ ] **Step 1: Remove the three fields from `config.py`**

Delete `backend_config: dict[str, dict] = {}` from `WarrenConfig`, and `nanoclaw_db: str = ""` + `nanoclaw_ipc_dir: str = ""` from `Settings`. Keep `internal_secret` and `backend`.

- [ ] **Step 2: Confirm no remaining references**

Run: `cd server && grep -rn "backend_config\|nanoclaw_db\|nanoclaw_ipc_dir" src/ tests/`
Expected: zero hits.

- [ ] **Step 3: Delete the two backend_config tests in `test_config.py`**

Remove `test_config_with_backend_config` and `test_config_without_backend_config`.

- [ ] **Step 4: Lint + test**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "refactor: remove nanoclaw config fields"
```

---

### Task 6: Clean Docker entrypoint

**Files:**
- Modify: `server/entrypoint.sh` — remove the nanoclaw IPC dir setup (~8-10)

- [ ] **Step 1: Remove the nanoclaw lines**

Delete:
```bash
    # Ensure nanoclaw IPC dirs are writable by appuser (nanoclaw runs as root)
    mkdir -p /data/nanoclaw/ipc/warren/messages
    chown -R appuser:appuser /data/nanoclaw/ipc/warren
```

- [ ] **Step 2: Sanity-check the script parses**

Run: `bash -n server/entrypoint.sh`
Expected: no output (valid syntax).

- [ ] **Step 3: Commit**

```bash
git add -A && git commit -m "chore: drop nanoclaw IPC dir setup from entrypoint"
```

---

### Task 7: Remove the NanoClaw git submodule

**Files:**
- Delete: `.gitmodules` (only entry is nanoclaw)
- Delete: `nanoclaw/` (submodule working tree)
- Modify: `.git/config` (remove submodule section)

- [ ] **Step 1: Deinit and remove the submodule**

```bash
git submodule deinit -f nanoclaw
git rm -f nanoclaw
rm -rf .git/modules/nanoclaw
```

- [ ] **Step 2: Remove the now-empty `.gitmodules`**

Run: `cat .gitmodules`
Expected: empty or only the nanoclaw section. If empty/only-nanoclaw:
```bash
git rm -f .gitmodules
```

- [ ] **Step 3: Verify clean status**

Run: `git status && git config --file .git/config --get-regexp submodule || true`
Expected: no `submodule.nanoclaw` section remains; `nanoclaw/` gone.

- [ ] **Step 4: Commit**

```bash
git add -A && git commit -m "chore: remove nanoclaw git submodule"
```

---

### Task 8: Update docs and skills; delete nanoclaw design docs

**Files:**
- Modify: `CLAUDE.md` — rewrite intro, architecture list, key abstractions, deploy section, callback-types section to drop nanoclaw
- Modify: `README.md` — description, ASCII diagram, prerequisites, clone command (drop `--recurse-submodules`), `WARREN_NANOCLAW_*` env rows
- Modify: `.claude/skills/setup/SKILL.md` (~51), `.claude/skills/customize/SKILL.md` (~18), `.claude/skills/debug/SKILL.md` (nanoclaw references)
- Delete: `docs/plans/2026-02-20-nanoclaw-integration-design.md`, `-integration-plan.md`, `-service-design.md`, `-service-plan.md`

- [ ] **Step 1: Delete the four nanoclaw design docs**

```bash
git rm docs/plans/2026-02-20-nanoclaw-integration-design.md \
       docs/plans/2026-02-20-nanoclaw-integration-plan.md \
       docs/plans/2026-02-20-nanoclaw-service-design.md \
       docs/plans/2026-02-20-nanoclaw-service-plan.md
```
(Leave other dated historical plans untouched — they are records, not live docs.)

- [ ] **Step 2: Rewrite `CLAUDE.md`**

Replace nanoclaw framing with the WebSocket-proxy/Orca model: intro sentence, the `adapters/` file list (drop `nanoclaw.py`, `ipc.py`, `nanoclaw_db.py`), key-abstractions bullets, the "Deploy with NanoClaw" section, and the "NanoClaw Callback Types" section. Reference `PROTOCOL.md` for the WebSocket protocol.

- [ ] **Step 3: Rewrite `README.md`**

Update the one-line description, ASCII flow diagram (Warren → WebSocket → Agent), prerequisites, `git clone` (remove `--recurse-submodules`), and remove the `WARREN_NANOCLAW_IPC_DIR` / `WARREN_NANOCLAW_DB` env-var rows. Keep `WARREN_INTERNAL_SECRET` (websocket auth).

- [ ] **Step 4: Update the three skills**

In `setup`, `customize`, and `debug` SKILL.md files, replace nanoclaw references with websocket/orca equivalents (backend options, adapter list, debug steps).

- [ ] **Step 5: Final repo-wide nanoclaw sweep**

Run: `grep -rin nanoclaw . --exclude-dir=.git`
Expected: only acceptable residue — incidental mentions inside *other* historical `docs/plans/*` files. Zero hits under `server/src`, `server/tests`, `creation/`, `CLAUDE.md`, `README.md`, `.claude/skills/`. If any code/doc-in-scope hit remains, fix it.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "docs: remove nanoclaw references from docs and skills"
```

---

### Task 9: Full verification

- [ ] **Step 1: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: PASS.

- [ ] **Step 2: Full test suite**

Run: `cd server && uv run pytest -q`
Expected: PASS, no skipped-due-to-import-error, no collection errors.

- [ ] **Step 3: App boots and routes resolve**

Run: `cd server && uv run python -c "from warren.app import create_app; app = create_app(); print(sorted({r.path for r in app.routes}))"`
Expected: prints routes; includes `/api/agent/ws`, `/monitor/tasks`; excludes any `/internal/nanoclaw/*`.

- [ ] **Step 4: Confirm no nanoclaw imports survive**

Run: `cd server && grep -rin "nanoclaw\|from warren.ipc\|write_ipc" src/ tests/`
Expected: zero hits.

---

## Open questions / out of scope

1. **Frontend monitor view.** The R1 `creation/` monitor view still renders a task list and (likely) pause/resume controls that are now permanently empty/no-op. Cleaning that UI is a separate frontend task — not included here to keep changes minimal. Flag for follow-up if the empty monitor view is undesirable.
2. **Orca adapter.** Left untouched. The earlier architectural sketch suggested Orca could become an external WS client too, but that is a separate decision beyond "drop nanoclaw."
3. **`PROTOCOL.md` / `examples/agent.py`** already describe the websocket protocol and need no nanoclaw removal.
