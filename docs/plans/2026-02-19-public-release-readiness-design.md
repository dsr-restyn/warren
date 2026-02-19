# Public Release Readiness Design

**Goal:** Prepare Warren for open-source release on GitHub so other Rabbit R1 users can self-host it.

**Scope:** Fix security blockers, clean up dev artifacts, improve onboarding docs, unify admin auth, harden Docker/CI. No new features.

**Release model:** Public GitHub repo, MIT license, self-hosted by users via Docker or bare-metal.

---

## 1. Security & Secret Scrubbing

### Leaked API Key

`.secret.wormhole` contains a live Anthropic API key and is committed to git history. This is the single hardest blocker.

- Revoke the key immediately in the Anthropic dashboard (manual step).
- Use `git filter-repo --path .secret.wormhole --invert-paths` to remove the file from all commits.
- Force-push to origin (safe — solo developer, repo not yet public).
- Add to `.gitignore`: `.secret.*`, `*.wormhole`.

### Unified Admin Auth

Currently, admin endpoints accept the token as a URL query parameter (`?admin_token=...`). URLs get logged by servers and proxies. Replace with a unified pattern:

- **Browser flow:** Visit `/admin`, enter the admin token in a form. Token is stored in a cookie. All admin endpoints check for this cookie.
- **Script/curl flow:** Pass token via `X-Admin-Token` header.
- The `require_admin` dependency checks cookie OR header. Query param auth is removed entirely.
- Applies to: `/pair`, `/pair/qr`, `/install/qr`, `PUT /config/commands`, and any future `/config/*` endpoints.
- Update `scripts/update-commands.sh` to use the header.

### Startup Validation

The server starts successfully even if `ANTHROPIC_API_KEY` is not set. Claude subprocesses silently fail with auth errors. Add a startup check that fails fast with a clear error message.

---

## 2. Docker & Build

### `.dockerignore`

Create `.dockerignore` to exclude: `.venv/`, `.git/`, `docs/plans/`, `.entire/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.ruff_cache/`, `.secret.*`, `.env`, `*.db`.

### Entire CLI

Keep in Dockerfile — it's part of the Claude workflow.

### Reload Mode

`__main__.py` has `reload=True` (uvicorn dev reload). Change to `reload=False` by default. Gate behind `WARREN_DEV=1` env var for local development.

### Switch to uv

Replace `pip install --no-cache-dir .` with `uv sync` in the Dockerfile. Matches the dev workflow and is faster.

---

## 3. Artifact Cleanup

### Remove `docs/plans/`

Contains private context (domain names, personal project names, AI session artifacts). Delete all files. The code is the documentation now.

### Remove dev tooling from tracking

- Add `.claude/` and `.entire/` to `.gitignore`.
- Remove from git index (`git rm --cached`).

### Gate STT Spike

The PTT/MediaRecorder code in `creation/js/app.js` records audio but sends it nowhere (`// TODO: send to /transcribe`). Gate behind a feature flag — only activate when `?stt=1` is in the URL. Add a note in README mentioning STT as experimental/planned.

---

## 4. Onboarding & Documentation

### README Rewrite

Current README covers the basics but has gaps. Rewrite to include:

- Clear prerequisites (Docker, Anthropic API key, Claude Code CLI, R1 device)
- Complete environment variable table (all 7 vars, not just 3)
- Step-by-step Docker setup: clone, copy example config, set env vars, `docker compose up`
- Step-by-step bare-metal setup: Python 3.11+, uv, Claude Code CLI install, config, run
- Pairing your R1: explain the `/admin` page and `/install/qr` flow clearly
- Architecture overview (keep existing diagram)
- Experimental features note (STT)

### `config.yaml.example`

Add the `commands` section with example actions and templates. Add inline comments explaining each field.

### `CONTRIBUTING.md`

Brief guide: how to run tests, lint, and submit PRs.

---

## 5. CI Improvements

### Pin Python Version

Add `python-version: "3.11"` to the CI setup step.

### Docker Build Test

Add a CI job that runs `docker build` to catch Dockerfile regressions. Does not push an image.
