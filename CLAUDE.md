# CLAUDE.md

## What is this

Warren bridges Rabbit R1 to Claude Code sessions over HTTPS. A FastAPI server
manages Claude Code CLI subprocesses. An R1 Creation provides the 240x282 UI.

## Commands

cd server && uv sync --extra dev    # Setup
cd server && uv run ruff check src/ tests/   # Lint
cd server && uv run pytest tests/ -v         # Test
cd server && uv run python -m warren         # Run

## Architecture

server/src/warren/
  app.py            # FastAPI, endpoints, SSE
  claude_runner.py  # Claude CLI subprocess manager
  lifecycle.py      # Background session lifecycle sweep
  auth.py           # QR pairing, device tokens
  db.py             # SQLite (sessions, tokens)
  config.py         # pydantic-settings + YAML

creation/           # R1 WebView (vanilla HTML/CSS/JS)
