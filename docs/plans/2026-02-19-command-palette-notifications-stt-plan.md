# Command Palette, Notifications, STT Spike — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Reduce R1 typing friction with a server-managed command palette, alert the user when Claude finishes via audio/visual notification, and spike STT mic access on the R1 WebView.

**Architecture:** Server-side adds `commands` to config.yaml, a `messages` table for history, and two new endpoints (`GET /commands`, `GET /history`). Frontend adds a notification overlay (Web Audio + CSS), a command palette view, and an exploratory MediaRecorder test.

**Tech Stack:** FastAPI, SQLite/aiosqlite, pydantic, vanilla JS, Web Audio API, MediaRecorder API

---

### Task 1: Config — Add commands model

**Files:**
- Modify: `server/src/warren/config.py`
- Test: `server/tests/test_config.py`

**Step 1: Write the failing test**

Add to `server/tests/test_config.py`:

```python
def test_config_with_commands(tmp_path):
    """Commands section parsed from YAML config."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
        "commands": {
            "actions": [
                {"label": "RUN TESTS", "prompt": "run the test suite"},
            ],
            "templates": [
                {"label": "FIX BUG", "prompt": "fix the bug in {description}"},
            ],
        },
    }))

    config = load_config(str(config_file))
    assert len(config.commands.actions) == 1
    assert config.commands.actions[0].label == "RUN TESTS"
    assert config.commands.actions[0].prompt == "run the test suite"
    assert len(config.commands.templates) == 1
    assert "{description}" in config.commands.templates[0].prompt


def test_config_without_commands(tmp_path):
    """Commands section is optional — defaults to empty."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {"test": {"path": "/tmp"}},
    }))

    config = load_config(str(config_file))
    assert config.commands.actions == []
    assert config.commands.templates == []
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: FAIL — `WarrenConfig` has no `commands` attribute

**Step 3: Write minimal implementation**

Add to `server/src/warren/config.py` (before `WarrenConfig`):

```python
class ActionConfig(BaseModel):
    label: str
    prompt: str


class TemplateConfig(BaseModel):
    label: str
    prompt: str


class CommandsConfig(BaseModel):
    actions: list[ActionConfig] = []
    templates: list[TemplateConfig] = []
```

Add field to `WarrenConfig`:

```python
class WarrenConfig(BaseModel):
    repos: dict[str, RepoConfig] = {}
    commands: CommandsConfig = CommandsConfig()
    max_concurrent_sessions: int = 4
    # ... rest unchanged
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: All PASS

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 6: Commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: add commands config model (actions + templates)"
```

---

### Task 2: DB — Add messages table

**Files:**
- Modify: `server/src/warren/db.py`
- Test: `server/tests/test_db.py`

**Step 1: Write the failing tests**

Add to `server/tests/test_db.py`:

```python
class TestMessages:
    async def test_save_and_list_messages(self, db):
        await db.save_message("s1", "run tests")
        await db.save_message("s1", "fix the bug")
        messages = await db.list_recent_messages(limit=10)
        assert len(messages) == 2
        assert messages[0]["content"] == "fix the bug"  # most recent first
        assert messages[1]["content"] == "run tests"

    async def test_list_messages_respects_limit(self, db):
        for i in range(5):
            await db.save_message("s1", f"msg {i}")
        messages = await db.list_recent_messages(limit=3)
        assert len(messages) == 3

    async def test_list_messages_cross_session(self, db):
        await db.save_message("s1", "from session 1")
        await db.save_message("s2", "from session 2")
        messages = await db.list_recent_messages(limit=10)
        assert len(messages) == 2

    async def test_list_messages_deduplicates(self, db):
        await db.save_message("s1", "run tests")
        await db.save_message("s2", "run tests")
        messages = await db.list_recent_messages(limit=10)
        assert len(messages) == 1
        assert messages[0]["content"] == "run tests"
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_db.py::TestMessages -v`
Expected: FAIL — `Database` has no `save_message` method

**Step 3: Write minimal implementation**

Add to the `executescript` in `Database.initialize()`, after pairing_tokens table:

```sql
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

Add methods to `Database`:

```python
# -- Messages --

async def save_message(self, session_id: str, content: str) -> None:
    await self._db.execute(
        "INSERT INTO messages (session_id, content, created_at) VALUES (?, ?, ?)",
        (session_id, content, self._now()),
    )
    await self._db.commit()

async def list_recent_messages(self, limit: int = 20) -> list[dict]:
    cursor = await self._db.execute(
        "SELECT content, MAX(created_at) as created_at "
        "FROM messages GROUP BY content "
        "ORDER BY MAX(created_at) DESC LIMIT ?",
        (limit,),
    )
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_db.py -v`
Expected: All PASS

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 6: Commit**

```bash
git add server/src/warren/db.py server/tests/test_db.py
git commit -m "feat: add messages table for command history"
```

---

### Task 3: App — Add /commands endpoint

**Files:**
- Modify: `server/src/warren/app.py`
- Test: `server/tests/test_app.py`

**Step 1: Write the failing test**

Add to `server/tests/test_app.py`. First update the `client` fixture to include commands in config:

```python
# Update the config_file.write_text in the existing client fixture:
config_file.write_text(yaml.dump({
    "repos": {"test-repo": {"path": str(tmp_path)}},
    "max_concurrent_sessions": 2,
    "commands": {
        "actions": [
            {"label": "RUN TESTS", "prompt": "run the test suite"},
        ],
        "templates": [
            {"label": "FIX BUG", "prompt": "fix the bug in {description}"},
        ],
    },
}))
```

Then add the test class:

```python
class TestCommands:
    async def _auth_header(self, client) -> dict:
        pair = await client.get("/pair?admin_token=test-admin")
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_commands_requires_auth(self, client):
        resp = await client.get("/commands")
        assert resp.status_code == 401

    async def test_commands_returns_actions_and_templates(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/commands", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["actions"]) == 1
        assert data["actions"][0]["label"] == "RUN TESTS"
        assert len(data["templates"]) == 1
        assert data["templates"][0]["label"] == "FIX BUG"
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_app.py::TestCommands -v`
Expected: FAIL — 404 (no /commands route)

**Step 3: Write minimal implementation**

Add to `server/src/warren/app.py`, after the `/repos` endpoint:

```python
# -- Commands --

@app.get("/commands")
async def list_commands(request: Request, _token: str = Depends(require_auth)):
    config = request.app.state.config
    return {
        "actions": [
            {"label": a.label, "prompt": a.prompt}
            for a in config.commands.actions
        ],
        "templates": [
            {"label": t.label, "prompt": t.prompt}
            for t in config.commands.templates
        ],
    }
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_app.py -v`
Expected: All PASS

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: add GET /commands endpoint for server-managed quick actions"
```

---

### Task 4: App — Add /history endpoint + store messages

**Files:**
- Modify: `server/src/warren/app.py`
- Test: `server/tests/test_app.py`

**Step 1: Write the failing test**

Add to `server/tests/test_app.py`:

```python
class TestHistory:
    async def _auth_header(self, client) -> dict:
        pair = await client.get("/pair?admin_token=test-admin")
        token = pair.json()["pairing_token"]
        confirm = await client.post("/pair/confirm", json={
            "pairing_token": token, "device_name": "test"
        })
        device_token = confirm.json()["device_token"]
        return {"Authorization": f"Bearer {device_token}"}

    async def test_history_requires_auth(self, client):
        resp = await client.get("/history")
        assert resp.status_code == 401

    async def test_history_empty(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/history", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_history_returns_messages(self, client):
        headers = await self._auth_header(client)
        # Create a session (stores initial message)
        await client.post(
            "/sessions",
            json={"repo": "test-repo", "message": "hello world"},
            headers=headers,
        )
        resp = await client.get("/history", headers=headers)
        assert resp.status_code == 200
        messages = resp.json()
        assert len(messages) == 1
        assert messages[0]["content"] == "hello world"

    async def test_history_respects_limit(self, client):
        headers = await self._auth_header(client)
        resp = await client.get("/history?limit=5", headers=headers)
        assert resp.status_code == 200
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_app.py::TestHistory -v`
Expected: FAIL — 404 (no /history route) or missing message storage

**Step 3: Write minimal implementation**

Add the `/history` endpoint to `server/src/warren/app.py`:

```python
# -- History --

@app.get("/history")
async def list_history(
    limit: int = 20,
    db: Database = Depends(get_db),
    _token: str = Depends(require_auth),
):
    messages = await db.list_recent_messages(limit=limit)
    return messages
```

Add `db.save_message()` call in `create_session`, right after the DB insert:

```python
await db.create_session(session_id, name, body.repo)
await db.save_message(session_id, body.message)
```

Add `db.save_message()` call in `send_message`, right after `db.touch()`:

```python
await db.touch(session_id)
await db.save_message(session_id, body.message)
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_app.py -v`
Expected: All PASS

**Step 5: Lint + full test suite**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest tests/ -v`
Expected: All clean, all pass

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: add GET /history endpoint, store user messages"
```

---

### Task 5: Creation — Notification system

**Files:**
- Create: `creation/js/notify.js`
- Modify: `creation/index.html`
- Modify: `creation/css/styles.css`
- Modify: `creation/js/app.js`

**Step 1: Create notification module**

Create `creation/js/notify.js`:

```javascript
/**
 * Warren notification system.
 * CRT-style audio beep + visual overlay when Claude completes a task.
 */
const Notify = (() => {
  let _lastInputTime = 0;
  const QUIET_THRESHOLD_MS = 5000;

  /** Track user input activity. */
  function markActivity() {
    _lastInputTime = Date.now();
  }

  /** Play a CRT-style beep via Web Audio API. */
  function _beep() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "square";
      osc.frequency.value = 440;
      gain.gain.value = 0.15;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.15);
    } catch (_) {
      // Web Audio not available — skip silently
    }
  }

  /** Show visual overlay. */
  function _flash() {
    const overlay = document.getElementById("notify-overlay");
    if (!overlay) return;
    overlay.classList.add("visible");
    setTimeout(() => overlay.classList.remove("visible"), 2000);
  }

  /** Fire notification if user has been idle. */
  function fire() {
    if (Date.now() - _lastInputTime < QUIET_THRESHOLD_MS) return;
    _beep();
    _flash();
  }

  return { markActivity, fire };
})();
```

**Step 2: Add overlay HTML to index.html**

Add before `</body>` in `creation/index.html`:

```html
<!-- Completion notification overlay -->
<div id="notify-overlay" class="notify-overlay">
  <div class="notify-text">TASK COMPLETE</div>
</div>

<script src="js/notify.js?v=9"></script>
```

Update all `?v=8` to `?v=9` in script/link tags.

**Step 3: Add notification CSS**

Add to end of `creation/css/styles.css`:

```css
/* Completion notification overlay */
.notify-overlay {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: rgba(0, 10, 0, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9000;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.3s ease-out;
}

.notify-overlay.visible {
  opacity: 1;
}

.notify-text {
  color: #33ff33;
  font-size: 16px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 3px;
  text-shadow: 0 0 20px rgba(51, 255, 51, 0.8), 0 0 40px rgba(51, 255, 51, 0.4);
  animation: notify-pulse 0.5s ease-in-out 3;
}

@keyframes notify-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}
```

**Step 4: Wire notification into app.js**

In `app.js`, modify `handleEvent`:

```javascript
// In the "result" case:
case "result":
  if (event.summary) appendMsg("msg-result", event.summary);
  updateChatStatus("waiting");
  Notify.fire();
  break;
```

Add `Notify.markActivity()` in `sendMsg()`:

```javascript
async function sendMsg() {
  const text = msgInput.value.trim();
  if (!text || !currentSessionId) return;
  Notify.markActivity();
  // ... rest unchanged
```

Also mark activity on keyboard input:

```javascript
msgInput.addEventListener("keydown", (e) => {
  Notify.markActivity();
  if (e.key === "Enter") sendMsg();
});
```

**Step 5: Verify**

Open in browser, test notification fires after idle period. Test it doesn't fire immediately after sending a message.

**Step 6: Commit**

```bash
git add creation/
git commit -m "feat: add CRT-style completion notification (audio beep + visual overlay)"
```

---

### Task 6: Creation — Command palette UI

**Files:**
- Modify: `creation/js/api.js`
- Modify: `creation/js/app.js`
- Modify: `creation/index.html`
- Modify: `creation/css/styles.css`

**Step 1: Add API methods**

Add to `creation/js/api.js`, inside the module (before `return`):

```javascript
async function fetchCommands() {
  return _fetch("/commands");
}

async function fetchHistory() {
  return _fetch("/history?limit=10");
}
```

Add to the return object:

```javascript
return {
  // ... existing exports
  fetchCommands,
  fetchHistory,
};
```

**Step 2: Add palette HTML**

Add to `creation/index.html`, after the `view-new` div:

```html
<!-- Command Palette Overlay -->
<div id="view-palette" class="palette-overlay">
  <div class="header">
    <button id="btn-back-palette" class="btn-back">&lt;-</button>
    <span class="title">COMMANDS</span>
  </div>
  <div id="palette-list" class="scroll-area"></div>
</div>
```

Modify the chat view footer to add a CMD button. Replace the existing footer div in `view-chat`:

```html
<div class="footer">
  <div id="ptt-indicator" class="ptt hidden">Listening...</div>
  <div class="chat-input-row">
    <input id="msg-input" type="text" placeholder="> _" class="msg-input">
    <button id="btn-cmd" class="btn-cmd">[CMD]</button>
  </div>
</div>
```

**Step 3: Add palette CSS**

Add to `creation/css/styles.css`:

```css
/* Command palette overlay */
.palette-overlay {
  display: none;
  flex-direction: column;
  position: fixed;
  top: 0;
  left: 0;
  width: 240px;
  height: 282px;
  background: #0a0a0a;
  z-index: 8000;
}

.palette-overlay.active {
  display: flex;
}

.palette-section {
  padding: 4px 8px 0;
  font-size: 10px;
  color: #0a6e0a;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.palette-item {
  padding: 5px 8px 5px 16px;
  font-size: 11px;
  cursor: pointer;
  border-bottom: 1px solid #0a3a0a;
}

.palette-item:hover,
.palette-item.selected {
  background: #0a1a0a;
}

.palette-item.selected::before {
  content: "> ";
  color: #33ff33;
  text-shadow: 0 0 8px rgba(51, 255, 51, 0.6);
}

/* Chat input row with CMD button */
.chat-input-row {
  display: flex;
  gap: 4px;
}

.chat-input-row .msg-input {
  flex: 1;
}

.btn-cmd {
  background: transparent;
  border: 1px solid #0a6e0a;
  color: #0a6e0a;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 9px;
  padding: 2px 4px;
  cursor: pointer;
  white-space: nowrap;
}

.btn-cmd:active {
  border-color: #33ff33;
  color: #33ff33;
}
```

**Step 4: Add palette logic to app.js**

Add palette state and rendering logic inside the IIFE in `app.js`:

```javascript
// Palette state
const paletteOverlay = document.getElementById("view-palette");
const paletteList = document.getElementById("palette-list");
let paletteItems = [];
let paletteIndex = 0;
let paletteOpen = false;

async function openPalette() {
  paletteList.textContent = "";
  paletteItems = [];
  paletteIndex = 0;
  paletteOpen = true;

  try {
    const [cmds, history] = await Promise.all([
      Warren.fetchCommands(),
      Warren.fetchHistory(),
    ]);

    // Actions
    if (cmds.actions.length > 0) {
      const header = document.createElement("div");
      header.className = "palette-section";
      header.textContent = "ACTIONS";
      paletteList.appendChild(header);

      cmds.actions.forEach((a) => {
        paletteItems.push({ type: "action", label: a.label, prompt: a.prompt });
        const el = document.createElement("div");
        el.className = "palette-item";
        el.textContent = a.label;
        el.addEventListener("click", () => selectPaletteItem(paletteItems.length - 1));
        paletteList.appendChild(el);
      });
    }

    // Templates
    if (cmds.templates.length > 0) {
      const header = document.createElement("div");
      header.className = "palette-section";
      header.textContent = "TEMPLATES";
      paletteList.appendChild(header);

      cmds.templates.forEach((t) => {
        paletteItems.push({ type: "template", label: t.label, prompt: t.prompt });
        const el = document.createElement("div");
        el.className = "palette-item";
        el.textContent = t.label;
        el.addEventListener("click", () => selectPaletteItem(paletteItems.length - 1));
        paletteList.appendChild(el);
      });
    }

    // Recents
    if (history.length > 0) {
      const header = document.createElement("div");
      header.className = "palette-section";
      header.textContent = "RECENT";
      paletteList.appendChild(header);

      history.forEach((m) => {
        const truncated = m.content.length > 30
          ? m.content.substring(0, 30) + "..."
          : m.content;
        paletteItems.push({ type: "recent", label: truncated, prompt: m.content });
        const el = document.createElement("div");
        el.className = "palette-item";
        el.textContent = truncated;
        el.addEventListener("click", () => selectPaletteItem(paletteItems.length - 1));
        paletteList.appendChild(el);
      });
    }

    renderPaletteSelection();
    paletteOverlay.classList.add("active");
  } catch (err) {
    paletteOpen = false;
  }
}

function closePalette() {
  paletteOverlay.classList.remove("active");
  paletteOpen = false;
}

function renderPaletteSelection() {
  const items = paletteList.querySelectorAll(".palette-item");
  items.forEach((el, i) => {
    el.classList.toggle("selected", i === paletteIndex);
  });
  // Scroll selected into view
  if (items[paletteIndex]) {
    items[paletteIndex].scrollIntoView({ block: "nearest" });
  }
}

function selectPaletteItem(index) {
  const item = paletteItems[index];
  if (!item) return;
  closePalette();

  if (item.type === "template") {
    // Pre-fill input with template, focus at first placeholder
    const match = item.prompt.match(/\{[^}]+\}/);
    if (match) {
      msgInput.value = item.prompt.replace(match[0], "");
      msgInput.focus();
    } else {
      msgInput.value = item.prompt;
      sendMsg();
    }
  } else {
    // Actions and recents — send immediately
    msgInput.value = item.prompt;
    sendMsg();
  }
}
```

**Step 5: Update Hardware bindings for palette navigation**

Modify the existing `scrollUp`, `scrollDown`, and `sideClick` bindings to handle palette state:

```javascript
Hardware.bind("scrollUp", () => {
  if (paletteOpen) {
    paletteIndex = Math.max(0, paletteIndex - 1);
    renderPaletteSelection();
  } else if (currentView === "sessions") {
    selectedIndex = Math.max(0, selectedIndex - 1);
    renderSessionList();
  } else if (currentView === "chat") {
    chatMessages.scrollTop -= 40;
  }
});

Hardware.bind("scrollDown", () => {
  if (paletteOpen) {
    paletteIndex = Math.min(paletteItems.length - 1, paletteIndex + 1);
    renderPaletteSelection();
  } else if (currentView === "sessions") {
    selectedIndex = Math.min(sessions.length - 1, selectedIndex + 1);
    renderSessionList();
  } else if (currentView === "chat") {
    chatMessages.scrollTop += 40;
  }
});

Hardware.bind("sideClick", () => {
  if (paletteOpen) {
    selectPaletteItem(paletteIndex);
  } else if (currentView === "sessions" && sessions[selectedIndex]) {
    openSession(sessions[selectedIndex]);
  } else if (currentView === "chat") {
    sendMsg();
  }
});
```

**Step 6: Wire up CMD button and back button**

```javascript
document.getElementById("btn-cmd").addEventListener("click", openPalette);
document.getElementById("btn-back-palette").addEventListener("click", closePalette);
```

**Step 7: Verify**

Open in browser. Click CMD, verify palette shows. Test scroll navigation with arrow keys. Test action sends immediately. Test template pre-fills input. Test back button closes palette.

**Step 8: Commit**

```bash
git add creation/
git commit -m "feat: add command palette with actions, templates, and recents"
```

---

### Task 7: STT Spike — Test mic access on R1

**Files:**
- Modify: `creation/js/app.js`

**Step 1: Add mic access test on long press**

Replace the existing `longPressStart` binding in `app.js`:

```javascript
Hardware.bind("longPressStart", () => {
  if (currentView !== "chat") return;

  // STT spike: test if R1 WebView grants mic access
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    appendMsg("msg-error", "MediaDevices API not available");
    return;
  }

  navigator.mediaDevices.getUserMedia({ audio: true })
    .then((stream) => {
      appendMsg("msg-result", "MIC ACCESS GRANTED");
      // Record audio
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

      // Store recorder reference for longPressEnd
      window._sttRecorder = recorder;
    })
    .catch((err) => {
      appendMsg("msg-error", "MIC DENIED: " + err.message);
    });
});

Hardware.bind("longPressEnd", () => {
  if (window._sttRecorder && window._sttRecorder.state === "recording") {
    window._sttRecorder.stop();
    window._sttRecorder = null;
    pttIndicator.classList.add("hidden");
  }
});
```

**Step 2: Verify**

Deploy to R1, long press side button. Check if "MIC ACCESS GRANTED" or "MIC DENIED" appears. This determines whether full STT is feasible.

**Step 3: Commit**

```bash
git add creation/js/app.js
git commit -m "spike: test MediaRecorder mic access on R1 long press"
```

---

### Task 8: Final verification + version bump

**Step 1: Run full server test suite**

Run: `cd server && uv run ruff check src/ tests/ && uv run pytest tests/ -v`
Expected: All clean, all pass

**Step 2: Verify all creation file versions are consistent**

Ensure all `?v=` params in `index.html` are set to `v=9`.

**Step 3: Commit any remaining changes**

```bash
git add -A
git commit -m "chore: final cleanup and version bump to v9"
```
