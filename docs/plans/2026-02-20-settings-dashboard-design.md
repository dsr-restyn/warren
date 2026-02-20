# Warren Settings Dashboard Design

## Goal

Add a browser-accessible settings dashboard so config changes (commands, per-repo model/prompt) don't require SSH + editing config.yaml manually.

## Architecture

Admin-gated SPA-style dashboard served at `/settings`. Vanilla HTML/CSS/JS with fetch-based saves to API endpoints. Config persisted to YAML and updated in memory. Matches existing admin cookie auth flow.

## 1. API Endpoints

### `GET /config` (admin-gated)

Returns all editable config sections:

```json
{
  "commands": {
    "actions": [{"label": "RUN TESTS", "prompt": "run the test suite"}],
    "templates": [{"label": "FIX BUG", "prompt": "fix the bug in {description}"}]
  },
  "repos": {
    "warren": {"model": "opus", "append_system_prompt": "This is Warren..."},
    "other-project": {"model": "", "append_system_prompt": ""}
  }
}
```

### `PUT /config/repos` (admin-gated)

Updates `model` and `append_system_prompt` per repo. Does NOT add/remove repos or change paths/git_urls.

```json
{
  "warren": {"model": "opus", "append_system_prompt": "..."},
  "other-project": {"model": "sonnet", "append_system_prompt": ""}
}
```

### `PUT /config/commands` (existing)

Already implemented. Updates actions and templates.

## 2. Settings Dashboard UI

Standalone HTML page at `/settings`. Not inside the R1 Creation (240x282 is too small for editing).

**Auth flow:** Page loads, tries `GET /config`. If 403, redirects to `/admin` login page. After login, cookie is set, redirects back to `/settings`.

**Layout:** Dark CRT theme (matching Warren aesthetic), full-screen friendly. Two sections:

**Commands section:**
- Action list: label + prompt fields per row, delete button, "Add action" button
- Template list: label + prompt fields per row, delete button, "Add template" button
- Save button PUTs to `/config/commands`

**Repos section:**
- Per repo: name (read-only), model dropdown (empty/opus/sonnet/haiku), system prompt textarea
- Save button PUTs to `/config/repos`

**Tech:** Single HTML file with inline CSS/JS. Vanilla JS, fetch-based. No framework.

## 3. Config Persistence

Add `save_repos()` to `config.py` mirroring existing `save_commands()`:
- Reads YAML, updates only `model` and `append_system_prompt` per repo
- Preserves `path`, `git_url`, and all other config fields
- Updates `app.state.config` in memory after save (no restart needed)

## Files Affected

**Server:**
- `server/src/warren/config.py` — add `save_repos()` helper
- `server/src/warren/app.py` — add `GET /config`, `PUT /config/repos`, serve settings page, admin redirect

**Dashboard:**
- `server/settings.html` (new) — standalone settings dashboard

**Tests:**
- `server/tests/test_config.py` — test `save_repos()`
- `server/tests/test_app.py` — test new endpoints (auth, GET, PUT round-trip)
