---
name: debug
description: Diagnose and fix Warren issues. Adapter failures, session problems, networking, configuration.
---

# Debug Warren

Systematic troubleshooting for Warren. Run diagnostics, parse output, fix
issues automatically.

**Principle:** Fix it. Don't tell the user to go fix it themselves.

## Diagnostic Steps

### 1. Check service health
```bash
curl -sf http://localhost:${WARREN_PORT:-4030}/health
```
If this fails, Warren isn't running. Check:
- Process running: `pgrep -f "warren"` or `docker ps`
- Port in use: `ss -tlnp | grep ${WARREN_PORT:-4030}`
- Logs: `journalctl -u warren --since "5 minutes ago"` or docker logs

### 2. Check configuration
```bash
cd server && uv run python -c "
from warren.config import Settings, load_config
s = Settings()
print(f'Backend: {s.backend}')
print(f'DB: {s.db}')
print(f'Config: {s.config}')
c = load_config(s.config)
print(f'Repos: {list(c.repos.keys())}')
print(f'Backend config: {c.backend_config}')
"
```

### 3. Check adapter connectivity
For the websocket backend:
- Confirm an agent is connected: `GET /monitor/health` reports
  `agent_websocket.connected_agents_count`
- Verify the agent uses the correct `WARREN_INTERNAL_SECRET` token
- Check the agent can reach `ws[s]://<host>/api/agent/ws` (TLS, firewall, NAT)

For the orca backend:
- Verify the `orca` CLI exists: `which orca`
- Check the Orca runtime is reachable: `orca status --json`

### 4. Check database
```bash
cd server && uv run python -c "
import asyncio, aiosqlite
async def check():
    db = await aiosqlite.connect('warren.db')
    tables = await (await db.execute(
        \"SELECT name FROM sqlite_master WHERE type='table'\"
    )).fetchall()
    print(f'Tables: {[t[0] for t in tables]}')
    sessions = await (await db.execute(
        'SELECT count(*), status FROM sessions GROUP BY status'
    )).fetchall()
    print(f'Sessions: {dict(sessions)}')
    await db.close()
asyncio.run(check())
"
```

### 5. Check session streaming
If SSE isn't working:
- Verify event queue exists for the session
- Check adapter is producing events
- Test with curl: `curl -N -H "Authorization: Bearer TOKEN" http://localhost:4030/sessions/SID/stream`

## Common Issues

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| 401 on all endpoints | Invalid device token | Re-pair via /admin |
| Session stays "working" | Claude subprocess hung | Check adapter tasks, kill stale processes |
| No SSE events | Event pump not running | Check logs for pump errors, restart |
| Config not loading | YAML syntax error | Validate with `python -c "import yaml; yaml.safe_load(open('config.yaml'))"` |
| Port already in use | Another instance running | `kill $(lsof -t -i:4030)` or change port |
