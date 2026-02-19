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
