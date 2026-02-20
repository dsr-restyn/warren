# NanoClaw Service Integration Design

## Summary

Deploy a forked NanoClaw alongside Warren as two Dokploy services on the
same VPS. Warren becomes the R1 gateway to NanoClaw's container-based agent
execution, scheduled tasks, and multi-agent orchestration.

The fork adds one file to NanoClaw: a Warren channel that sends responses
via HTTP callback. Warren writes IPC files for requests, receives callbacks
for responses, and reads NanoClaw's SQLite for monitoring data. The R1
Creation gets a new monitor view for system health, running agents, and
scheduled tasks.

**Supersedes:** The NanoClaw adapter stub (currently `NotImplementedError`)
gets a full implementation.

---

## Architecture

```
R1 Device
  |
  | HTTPS / SSE
  v
+-----------------------------------+
| Warren (Dokploy service)          |
|                                   |
| FastAPI                           |
| - R1 UI / auth / pairing         |
| - NanoClawAdapter                 |
|   - writes IPC files ------------|-------> shared volume
|   - receives HTTP callbacks <----|------+    /opt/warren-data/
|   - reads NanoClaw SQLite -------|--+   |
| - Monitor proxy endpoints        |  |   |
| - SSE streaming to R1            |  |   |
+-----------------------------------+  |   |
                                       |   |
+-----------------------------------+  |   |
| NanoClaw fork (Dokploy service)  |  |   |
|                                   |  |   |
| Node.js                          |  |   |
| - Warren channel (new) ----------|--+---+
|   - HTTP POST to Warren callback |
| - IPC watcher (reads task files) |
| - Container runner               |
| - Scheduler                      |
| - Group management               |
| - SQLite DB <--------------------|--+  (read by Warren)
+-----------------------------------+
        |
        | Docker socket (/var/run/docker.sock)
        v
  +-----------+  +-----------+
  | Agent     |  | Agent     |
  | Container |  | Container |
  +-----------+  +-----------+
```

---

## Part 1: NanoClaw Fork

**Repo:** Fork `github.com/gavrielc/nanoclaw` to `github.com/dsr-restyn/nanoclaw`.

### Changes (minimal)

**1. Add `src/channels/warren.ts`**

Implements the Channel interface:

```typescript
interface Channel {
  name: string;
  connect(): Promise<void>;
  sendMessage(jid: string, text: string): Promise<void>;
  isConnected(): boolean;
  ownsJid(jid: string): boolean;
  disconnect(): Promise<void>;
  setTyping?(jid: string, isTyping: boolean): Promise<void>;
}
```

Implementation:
- `name`: `"warren"`
- `ownsJid(jid)`: returns `true` for JIDs matching `warren:*`
- `sendMessage(jid, text)`: HTTP POST to `WARREN_CALLBACK_URL` with
  `{ session_id: jid.replace("warren:", ""), text }`
- `connect()` / `disconnect()`: no-ops (stateless HTTP)
- `isConnected()`: always `true`
- `setTyping(jid, isTyping)`: HTTP POST typing indicator to Warren

**2. Register in `src/index.ts`**

```typescript
if (process.env.WARREN_CALLBACK_URL) {
  const warrenChannel = new WarrenChannel({
    callbackUrl: process.env.WARREN_CALLBACK_URL,
    ...channelOpts,
  });
  channels.push(warrenChannel);
}
```

**3. Environment variable**

- `WARREN_CALLBACK_URL`: e.g., `http://warren:8000/internal/nanoclaw/callback`

That's it. No other NanoClaw code changes. Container runner, scheduler, IPC
watcher, group management all stay untouched.

---

## Part 2: Warren NanoClawAdapter

Replace the current `NotImplementedError` stub with a working adapter.

### Request Path (Warren → NanoClaw)

Warren writes JSON files to NanoClaw's IPC directory on the shared volume.

**Interactive session (new_session / user_message):**

Write to `{ipc_dir}/warren/messages/{timestamp}.json`:
```json
{
  "type": "message",
  "text": "the user's message",
  "sender": "warren:{session_id}",
  "timestamp": 1708382400000
}
```

The Warren group uses JID `warren:{session_id}` so NanoClaw routes
responses back through the Warren channel.

**Scheduled task:**

Write to `{ipc_dir}/warren/tasks/{task_id}.json`:
```json
{
  "type": "schedule_task",
  "task_id": "warren-task-{id}",
  "prompt": "the task prompt",
  "schedule": { "cron": "0 9 * * *" },
  "owner_group": "warren"
}
```

**Cancel:**

Write to `{ipc_dir}/warren/tasks/{task_id}.json`:
```json
{
  "type": "cancel_task",
  "task_id": "warren-task-{id}",
  "owner_group": "warren"
}
```

All writes use atomic temp-file-then-rename pattern.

### Response Path (NanoClaw → Warren)

**Callback endpoint:** `POST /internal/nanoclaw/callback`

NanoClaw's Warren channel POSTs response chunks:
```json
{
  "session_id": "abc123",
  "text": "Claude's response text",
  "type": "text"
}
```

The adapter:
1. Parses the callback payload
2. Creates a `BackendEvent(kind="text", session_id=..., data=...)`
3. Pushes to the session's event queue
4. Event pump routes to SSE for the R1

**Typing indicator:** `POST /internal/nanoclaw/typing`
```json
{
  "session_id": "abc123",
  "is_typing": true
}
```

Translated to a `BackendEvent(kind="status", data={"state": "working"})`.

### Monitoring (Warren reads NanoClaw's SQLite)

Warren opens NanoClaw's SQLite DB (read-only) from the shared volume for
monitoring endpoints. Key tables:

- `scheduled_tasks`: task list, cron/interval, last run, next run
- `chats`: group metadata, activity timestamps
- `task_run_logs`: execution history

Warren exposes proxy endpoints for the R1 Creation:

- `GET /monitor/health` — Warren + NanoClaw + Docker status
- `GET /monitor/agents` — running containers / active sessions
- `GET /monitor/tasks` — scheduled tasks with status

These endpoints are authenticated via `require_auth` (device token).

### start() / stop()

- `start()`: verify IPC directory exists and is writable, verify NanoClaw
  DB is readable, register the Warren group in NanoClaw's IPC if needed
- `stop()`: clean up, cancel pending operations

---

## Part 3: R1 Creation Monitor View

New view added to the Creation UI, accessible via `[MON]` button in the
sessions list footer.

### Layout

```
+------------------------+
| <- MONITOR        [ok] |
|                        |
| HEALTH                 |
|  Warren      [green]   |
|  NanoClaw    [green]   |
|  Docker      [green]   |
|                        |
| AGENTS (2)             |
|  > repo-a: working...  |
|  > repo-b: idle        |
|                        |
| TASKS (3)              |
|  > daily-report  09:00 |
|  > backup        00:00 |
|  > cleanup      paused |
|                        |
+------------------------+
| [<- BACK]              |
+------------------------+
```

### Interactions

- **Click agent** → opens chat/log view for that session
- **Click task** → shows task detail with pause/resume controls
- **Auto-refresh** — polls monitor endpoints every 5 seconds
- **Health colors** — green/yellow/red dots matching CRT aesthetic

### New API Endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/monitor/health` | System health (Warren, NanoClaw, Docker) |
| GET | `/monitor/agents` | Running containers and active sessions |
| GET | `/monitor/tasks` | Scheduled tasks with status |
| POST | `/monitor/tasks/{id}/pause` | Pause a scheduled task |
| POST | `/monitor/tasks/{id}/resume` | Resume a scheduled task |

Task pause/resume writes IPC files to NanoClaw's task directory.

### Files Modified

```
creation/
  index.html        # Add #view-monitor DOM
  css/styles.css    # Monitor view styles
  js/app.js         # Monitor view logic, [MON] button
  js/api.js         # Add monitor endpoint calls
```

---

## Part 4: Deployment (Dokploy)

### Warren Service (existing, updated)

- Same FastAPI container
- **New volume mount:** `/opt/warren-data/` (shared with NanoClaw)
- **New env vars:**
  - `WARREN_BACKEND=nanoclaw`
  - NanoClaw DB path and IPC dir configured via `backend_config` in
    config.yaml

### NanoClaw Service (new)

**Dockerfile:**
```dockerfile
FROM node:22-slim

RUN npm install -g @anthropic-ai/claude-code

WORKDIR /app
COPY . .
RUN npm install

CMD ["npm", "start"]
```

**Dokploy configuration:**
- Docker socket mount: `/var/run/docker.sock:/var/run/docker.sock`
- Shared volume: `/opt/warren-data/:/app/data/`
- Environment variables:
  - `ANTHROPIC_API_KEY`
  - `WARREN_CALLBACK_URL=http://warren:8000/internal/nanoclaw/callback`
  - `DATA_DIR=/app/data`

### Shared Volume Structure

```
/opt/warren-data/
  ipc/
    warren/
      messages/     # Warren → NanoClaw interactive messages
      tasks/        # Warren → NanoClaw scheduled tasks
  nanoclaw.db       # NanoClaw's SQLite (read by Warren)
```

### Networking

Both services on the same Dokploy Docker network. Warren reaches NanoClaw
by service name. NanoClaw reaches Warren's callback endpoint by service
name.

### Setup Flow

1. Fork NanoClaw, add Warren channel
2. Create NanoClaw service in Dokploy (Docker source from fork repo)
3. Configure shared volume in both services
4. Mount Docker socket in NanoClaw service
5. Set env vars in both services
6. Set `WARREN_BACKEND=nanoclaw` in Warren
7. Deploy both
8. Verify: R1 → Warren → NanoClaw → container → response → R1

---

## Part 5: Initial Scope

### Day 1
- Interactive Claude sessions via NanoClaw containers (same UX as
  DirectAdapter but containerized)
- Scheduled task creation from R1 command palette
- Monitor view: health + running agents + task list

### Later
- Task pause/resume from R1
- Multi-agent workflows
- Container resource configuration from R1
- NanoClaw group management

---

## New/Modified Files

### NanoClaw Fork
```
src/channels/warren.ts        # New: Warren channel implementation
src/index.ts                  # Modified: register Warren channel
```

### Warren
```
server/src/warren/adapters/nanoclaw.py   # Replace stub with full impl
server/src/warren/app.py                 # Add callback + monitor endpoints
server/tests/test_nanoclaw_adapter.py    # New: adapter tests
server/tests/test_monitor.py             # New: monitor endpoint tests
```

### R1 Creation
```
creation/index.html            # Add monitor view DOM
creation/css/styles.css        # Monitor styles
creation/js/app.js             # Monitor view logic
creation/js/api.js             # Monitor API calls
```

---

## Dependencies

- **Warren:** `aiosqlite` (already present) for reading NanoClaw's DB
- **NanoClaw fork:** No new dependencies (HTTP POST via built-in `fetch`)
- **VPS:** Docker Engine, Dokploy
