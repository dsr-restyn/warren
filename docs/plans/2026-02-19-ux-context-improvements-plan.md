# Warren UX + Context Improvements Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Reduce friction in daily Warren usage on the R1 by adding per-repo model/prompt config, simplifying session creation, improving output readability, and making the command palette the primary input method.

**Architecture:** Four independent feature areas. Tasks 1-3 are server-side (config + runner). Tasks 4-6 are creation-side (HTML/CSS/JS). Each task is self-contained and testable independently.

**Tech Stack:** Python/FastAPI (server), vanilla HTML/CSS/JS (creation), pytest + httpx (tests)

---

### Task 1: Add model and append_system_prompt to RepoConfig

**Files:**
- Modify: `server/src/warren/config.py:12-14`
- Modify: `server/tests/test_config.py`

**Step 1: Write the failing test**

Add to `server/tests/test_config.py`:

```python
def test_repo_config_with_model_and_prompt(tmp_path):
    """Repo config accepts optional model and append_system_prompt fields."""
    from warren.config import load_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.dump({
        "repos": {
            "my-project": {
                "path": "/home/user/project",
                "model": "opus",
                "append_system_prompt": "This is a Python web app.",
            },
            "simple-repo": {
                "path": "/tmp/simple",
            },
        },
    }))

    config = load_config(str(config_file))
    assert config.repos["my-project"].model == "opus"
    assert config.repos["my-project"].append_system_prompt == "This is a Python web app."
    # Defaults to empty when not specified
    assert config.repos["simple-repo"].model == ""
    assert config.repos["simple-repo"].append_system_prompt == ""
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_config.py::test_repo_config_with_model_and_prompt -v`
Expected: FAIL — `RepoConfig` has no `model` or `append_system_prompt` attribute

**Step 3: Write minimal implementation**

In `server/src/warren/config.py`, update the `RepoConfig` class:

```python
class RepoConfig(BaseModel):
    path: str
    git_url: str = ""
    model: str = ""
    append_system_prompt: str = ""
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: ALL PASS

**Step 5: Commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: add model and append_system_prompt to RepoConfig"
```

---

### Task 2: Pass model and system prompt through ClaudeRunner

**Files:**
- Modify: `server/src/warren/claude_runner.py:63-79`
- Modify: `server/tests/test_claude_runner.py`

**Step 1: Write the failing tests**

Add to `server/tests/test_claude_runner.py` inside `TestBuildCommand`:

```python
    async def test_model_flag(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/project",
            model="opus",
        )
        assert "--model" in cmd
        idx = cmd.index("--model")
        assert cmd[idx + 1] == "opus"

    async def test_append_system_prompt_flag(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/project",
            append_system_prompt="You are a Python expert.",
        )
        assert "--append-system-prompt" in cmd
        idx = cmd.index("--append-system-prompt")
        assert cmd[idx + 1] == "You are a Python expert."

    async def test_no_flags_when_empty(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/project",
            model="",
            append_system_prompt="",
        )
        assert "--model" not in cmd
        assert "--append-system-prompt" not in cmd
```

**Step 2: Run tests to verify they fail**

Run: `cd server && uv run pytest tests/test_claude_runner.py::TestBuildCommand -v`
Expected: FAIL — `_build_command` doesn't accept `model` or `append_system_prompt`

**Step 3: Write minimal implementation**

Update `_build_command` in `server/src/warren/claude_runner.py`:

```python
    def _build_command(
        self,
        message: str,
        repo_path: str,
        resume_session_id: str | None = None,
        model: str = "",
        append_system_prompt: str = "",
    ) -> list[str]:
        """Build the claude CLI command."""
        cmd = [
            self._claude_bin,
            "-p", message,
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions",
        ]
        if resume_session_id is not None:
            cmd.extend(["--resume", resume_session_id])
        if model:
            cmd.extend(["--model", model])
        if append_system_prompt:
            cmd.extend(["--append-system-prompt", append_system_prompt])
        return cmd
```

Also update the `run` method signature and pass-through:

```python
    async def run(
        self,
        message: str,
        repo_path: str,
        resume_session_id: str | None = None,
        run_id: str | None = None,
        model: str = "",
        append_system_prompt: str = "",
    ) -> AsyncGenerator[dict, None]:
```

And update the `_build_command` call inside `run`:

```python
            cmd = self._build_command(
                message, repo_path, resume_session_id,
                model=model, append_system_prompt=append_system_prompt,
            )
```

**Step 4: Run tests to verify they pass**

Run: `cd server && uv run pytest tests/test_claude_runner.py -v`
Expected: ALL PASS

**Step 5: Commit**

```bash
git add server/src/warren/claude_runner.py server/tests/test_claude_runner.py
git commit -m "feat: pass --model and --append-system-prompt to Claude CLI"
```

---

### Task 3: Wire repo config through app endpoints + update example

**Files:**
- Modify: `server/src/warren/app.py:286-291,346-352`
- Modify: `server/tests/test_app.py`
- Modify: `server/config.yaml.example`

**Step 1: Write the failing test**

Add to `server/tests/test_app.py`. The test needs to verify that when a session is created for a repo with `model` and `append_system_prompt` configured, those values are passed to the runner. Use a mock to capture the args:

```python
class TestRepoConfig:
    async def test_create_session_passes_model_to_runner(self, authed_client):
        """Session creation passes repo model config to ClaudeRunner."""
        captured = {}

        async def mock_run(*args, **kwargs):
            captured.update(kwargs)
            yield {"type": "status", "state": "working"}
            yield {"type": "result", "session_id": "mock-123", "summary": "Done"}
            yield {"type": "status", "state": "waiting"}

        with patch("warren.app.ClaudeRunner.run", side_effect=mock_run):
            resp = await authed_client.post("/sessions", json={
                "repo": "test-repo",
                "message": "hello",
            })
            assert resp.status_code == 200

        assert captured.get("model") == "opus"
        assert "test system prompt" in captured.get("append_system_prompt", "")
```

This test needs the `authed_client` fixture to include a repo with model/prompt config. Update the fixture's config yaml to include:

```python
    config_file.write_text(yaml.dump({
        "repos": {"test-repo": {
            "path": str(tmp_path),
            "model": "opus",
            "append_system_prompt": "test system prompt",
        }},
    }))
```

**Important:** The existing `authed_client` fixture in `test_app.py` already creates a `test-repo` — update that fixture to add the new fields so all existing tests continue to work (model/prompt are optional, so they won't break existing assertions).

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_app.py::TestRepoConfig -v`
Expected: FAIL — `runner.run()` not receiving `model` kwarg

**Step 3: Write minimal implementation**

In `server/src/warren/app.py`, update the `create_session` endpoint. After line 273 (`repo_path = config.repos[body.repo].path`), extract the repo config:

```python
        repo_config = config.repos[body.repo]
        repo_path = repo_config.path
```

Then update the `runner.run()` call inside `_run()`:

```python
                async for event in runner.run(
                    message=body.message,
                    repo_path=repo_path,
                    model=repo_config.model,
                    append_system_prompt=repo_config.append_system_prompt,
                ):
```

Do the same for `send_message` endpoint — after getting `repo_path`, also get the repo config and pass model/prompt:

```python
        repo_config = config.repos[session["repo"]]
        repo_path = repo_config.path
        ...
                async for event in runner.run(
                    message=body.message,
                    repo_path=repo_path,
                    resume_session_id=claude_sid,
                    model=repo_config.model,
                    append_system_prompt=repo_config.append_system_prompt,
                ):
```

**Step 4: Update config.yaml.example**

Add the new fields to `server/config.yaml.example`:

```yaml
repos:
  my-project:
    path: /home/user/projects/my-project
    git_url: git@github.com:user/my-project.git
    # Optional: override the Claude model (default: sonnet).
    # Values: opus, sonnet, haiku, or a full model ID.
    model: opus
    # Optional: extra context appended to Claude's system prompt.
    # Use this to describe the project, constraints, or conventions.
    append_system_prompt: |
      This is a FastAPI web application.
      Always run tests after making changes.
```

**Step 5: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: ALL PASS

Run: `cd server && uv run ruff check src/ tests/`
Expected: clean

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py server/config.yaml.example
git commit -m "feat: wire per-repo model and system prompt through to sessions"
```

---

### Task 4: Simplify session creation in the R1 UI

**Files:**
- Modify: `creation/index.html:39-54`
- Modify: `creation/js/app.js:387-420,500-512`

**Step 1: Remove the name field from the new session form**

In `creation/index.html`, remove the NAME field from the new session form. The form should become:

```html
  <!-- New Session View -->
  <div id="view-new" class="view">
    <div class="header">
      <button id="btn-back-new" class="btn-back">&lt;-</button>
      <span class="title">NEW SESSION</span>
    </div>
    <div class="form-area">
      <label for="repo-select">REPO</label>
      <select id="repo-select" class="input"></select>
      <label for="initial-msg">PROMPT</label>
      <input id="initial-msg" type="text" placeholder="enter command..." class="input">
      <button id="btn-start" class="btn-primary">[ EXEC ]</button>
    </div>
  </div>
```

**Step 2: Update app.js — remove sessionName references**

In `creation/js/app.js`:

1. Remove the `sessionName` DOM ref (line 29: `const sessionName = document.getElementById("session-name");`)

2. Update `startSession()` — remove `sessionName.value.trim()` and pass `undefined` for name:

```javascript
  async function startSession() {
    const repo = repoSelect.value;
    const msg = initialMsg.value.trim();
    if (!repo || !msg) return;

    try {
      const data = await Warren.createSession(repo, msg);
      initialMsg.value = "";
      openSession({ id: data.session_id, name: data.name, repo: data.repo });
    } catch (err) {
      appendMsg("msg-error", "Failed to create session");
    }
  }
```

3. Update `loadRepos()` — auto-select and skip to prompt if only one repo:

```javascript
  async function loadRepos() {
    try {
      const repos = await Warren.fetchRepos();
      const names = Object.keys(repos);
      repoSelect.textContent = "";
      names.forEach((name) => {
        const opt = document.createElement("option");
        opt.value = name;
        opt.textContent = name;
        repoSelect.appendChild(opt);
      });
      // Auto-hide repo picker if only one repo
      const repoLabel = repoSelect.previousElementSibling;
      if (names.length <= 1) {
        repoSelect.style.display = "none";
        repoLabel.style.display = "none";
      } else {
        repoSelect.style.display = "";
        repoLabel.style.display = "";
      }
      // Focus the prompt input
      initialMsg.focus();
    } catch (err) {
      repoSelect.textContent = "";
      const opt = document.createElement("option");
      opt.textContent = "Error loading repos";
      repoSelect.appendChild(opt);
    }
  }
```

**Step 3: Verify manually**

The creation has no automated test suite — test by opening `creation/index.html` in a browser:
- The "NEW SESSION" view should show only REPO (if >1) and PROMPT fields
- With a single repo, only the PROMPT input and EXEC button are visible
- Session name auto-generates server-side from the message

**Step 4: Commit**

```bash
git add creation/index.html creation/js/app.js
git commit -m "feat: simplify session creation — remove name field, auto-hide single repo"
```

---

### Task 5: Output visual hierarchy and density

**Files:**
- Modify: `creation/css/styles.css:243-297`
- Modify: `creation/js/app.js:199-234`

**Step 1: Update CSS for visual hierarchy**

In `creation/css/styles.css`, replace the message styles (`.msg` through `.msg-result::before`) with:

```css
/* Chat messages — visual hierarchy */
.msg {
  padding: 3px 8px;
  font-size: 11px;
  line-height: 1.3;
}

.msg-user {
  background: #0a1a0a;
  padding: 4px 8px;
  margin-top: 6px;
  font-size: 11px;
  color: #33ff33;
  text-shadow: 0 0 4px rgba(51, 255, 51, 0.3);
}

.msg-user::before {
  content: "> ";
  font-weight: 700;
}

.msg-text {
  white-space: pre-wrap;
  word-break: break-word;
  text-shadow: 0 0 4px rgba(51, 255, 51, 0.3);
  margin-top: 2px;
}

.msg-text.truncated {
  max-height: 4.4em; /* ~4 lines at 1.1em line-height */
  overflow: hidden;
  position: relative;
}

.msg-text.truncated::after {
  content: "...";
  position: absolute;
  bottom: 0;
  right: 8px;
  background: #0a0a0a;
  padding-left: 4px;
  color: #0a6e0a;
}

.msg-text.expanded {
  max-height: none;
}

.msg-text.expanded::after {
  display: none;
}

.msg-tool {
  color: #0a6e0a;
  font-size: 10px;
  padding: 2px 8px 2px 10px;
  border-left: 2px solid #0a6e0a;
  margin-left: 6px;
}

.msg-tool::before {
  content: "[TOOL] ";
  color: #33ff33;
}

.msg-tool-group {
  color: #0a6e0a;
  font-size: 10px;
  padding: 2px 8px 2px 10px;
  border-left: 2px solid #0a6e0a;
  margin-left: 6px;
  cursor: pointer;
}

.msg-tool-group::before {
  content: "[TOOLS] ";
  color: #33ff33;
}

.msg-error {
  color: #ff3333;
  font-size: 10px;
  padding: 2px 8px 2px 10px;
  border-left: 2px solid #ff3333;
  margin-left: 6px;
  text-shadow: 0 0 4px rgba(255, 51, 51, 0.3);
}

.msg-error::before {
  content: "[ERR] ";
}

.msg-result {
  background: #0a2a0a;
  color: #33ff33;
  font-size: 12px;
  padding: 4px 8px;
  margin-top: 4px;
  font-weight: 700;
  text-shadow: 0 0 6px rgba(51, 255, 51, 0.5);
}

.msg-result::before {
  content: "[OK] ";
}
```

**Step 2: Update app.js — user messages, tool collapsing, text truncation, auto-scroll**

In `creation/js/app.js`, update `handleEvent` and `appendMsg` plus add new helpers:

1. Add a tool batching buffer above the `handleEvent` function:

```javascript
  let toolBuffer = [];
  let toolFlushTimer = null;
```

2. Add helper functions for tool collapsing and text truncation:

```javascript
  function flushToolBuffer() {
    if (toolBuffer.length === 0) return;
    if (toolBuffer.length === 1) {
      appendRawMsg("msg-tool", toolBuffer[0]);
    } else {
      const names = toolBuffer.map((t) => t.split(" ")[0]);
      const unique = [...new Set(names)];
      const summary = `${toolBuffer.length} tools: ${unique.join(", ")}`;
      const group = document.createElement("div");
      group.className = "msg msg-tool-group";
      group.textContent = summary;
      // Tap to expand
      const details = toolBuffer.slice();
      group.addEventListener("click", () => {
        if (group.nextElementSibling?.classList.contains("msg-tool")) return; // already expanded
        details.forEach((t) => {
          const el = document.createElement("div");
          el.className = "msg msg-tool";
          el.textContent = t;
          group.after(el);
        });
      });
      chatMessages.appendChild(group);
      chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    toolBuffer = [];
  }
```

3. Replace `handleEvent` to use the buffer and add user messages:

```javascript
  function handleEvent(event) {
    switch (event.type) {
      case "text":
        flushToolBuffer();
        appendTruncatedMsg("msg-text", event.content);
        break;
      case "tool": {
        const label = event.file
          ? event.action + " " + event.file
          : event.cmd
          ? "$ " + event.cmd
          : event.action;
        toolBuffer.push(label);
        clearTimeout(toolFlushTimer);
        toolFlushTimer = setTimeout(flushToolBuffer, 300);
        break;
      }
      case "result":
        flushToolBuffer();
        if (event.summary) appendRawMsg("msg-result", event.summary);
        updateChatStatus("waiting");
        Notify.fire();
        // Auto-scroll so result is near top of viewport
        setTimeout(() => {
          const results = chatMessages.querySelectorAll(".msg-result");
          const last = results[results.length - 1];
          if (last) last.scrollIntoView({ block: "start" });
        }, 50);
        break;
      case "status":
        flushToolBuffer();
        updateChatStatus(event.state);
        break;
      case "error":
        flushToolBuffer();
        appendRawMsg("msg-error", event.message || "Unknown error");
        updateChatStatus("error");
        break;
    }
  }
```

4. Rename old `appendMsg` to `appendRawMsg` and add `appendTruncatedMsg` and `appendUserMsg`:

```javascript
  function appendRawMsg(cls, text) {
    const div = document.createElement("div");
    div.className = "msg " + cls;
    div.textContent = text;
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendTruncatedMsg(cls, text) {
    const div = document.createElement("div");
    div.className = "msg " + cls + " truncated";
    div.textContent = text;
    // Tap to expand
    div.addEventListener("click", () => {
      div.classList.toggle("truncated");
      div.classList.toggle("expanded");
    });
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendUserMsg(text) {
    const div = document.createElement("div");
    div.className = "msg msg-user";
    div.textContent = text;
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }
```

5. Update `sendMsg()` to use `appendUserMsg` instead of `appendMsg("msg-text", "> " + text)`:

```javascript
    appendUserMsg(text);
```

6. Update ALL other calls from `appendMsg(` to `appendRawMsg(` — search the file for remaining `appendMsg(` calls and rename them. These are in:
   - `openPalette` catch block: `appendMsg("msg-error", ...)` → `appendRawMsg("msg-error", ...)`
   - `sendMsg` catch block: `appendMsg("msg-error", ...)` → `appendRawMsg("msg-error", ...)`
   - `startSession` catch block: `appendMsg("msg-error", ...)` → `appendRawMsg("msg-error", ...)`
   - STT spike handlers (longPressStart): all `appendMsg(` → `appendRawMsg(`

**Step 3: Verify manually**

Open the creation in a browser. Check that:
- User messages have `>` prefix and dim background
- Tool events get left border accent
- Multiple consecutive tools collapse into a single "[N tools]" line
- Text blocks truncate at ~4 lines with "..." — tap to expand
- Result `[OK]` lines are brighter and larger
- After a result arrives, it scrolls near the top of the view

**Step 4: Commit**

```bash
git add creation/css/styles.css creation/js/app.js
git commit -m "feat: output visual hierarchy — user msgs, tool collapsing, text truncation"
```

---

### Task 6: Command palette from session list

**Files:**
- Modify: `creation/index.html:17-19`
- Modify: `creation/js/app.js:255-327,369-385,500-514`
- Modify: `creation/js/api.js`

**Step 1: Add CMD button to sessions footer**

In `creation/index.html`, update the sessions footer to include both buttons:

```html
    <div class="footer">
      <div class="session-footer-row">
        <button id="btn-new-session" class="btn-primary">[ + NEW ]</button>
        <button id="btn-cmd-sessions" class="btn-cmd-lg">[ CMD ]</button>
      </div>
    </div>
```

**Step 2: Add CSS for the footer row**

In `creation/css/styles.css`, add after the `.btn-primary:active` rule:

```css
.session-footer-row {
  display: flex;
  gap: 4px;
}

.session-footer-row .btn-primary {
  flex: 1;
}

.btn-cmd-lg {
  background: transparent;
  border: 1px solid #0a6e0a;
  color: #0a6e0a;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 11px;
  font-weight: 700;
  padding: 6px 8px;
  cursor: pointer;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.btn-cmd-lg:active {
  border-color: #33ff33;
  color: #33ff33;
}
```

**Step 3: Update app.js — palette from sessions creates new session**

In `creation/js/app.js`:

1. Add a flag to track where the palette was opened from:

```javascript
  let paletteFromSessions = false;
```

2. Update `openPalette` to accept an optional source parameter — no changes needed to the function body itself, just track the source:

```javascript
  async function openPalette(fromSessions) {
    paletteFromSessions = !!fromSessions;
    // ... rest of existing openPalette code unchanged ...
  }
```

3. Update `selectPaletteItem` to handle session creation when opened from sessions list:

```javascript
  function selectPaletteItem(index) {
    const item = paletteItems[index];
    if (!item) return;
    closePalette();

    if (paletteFromSessions) {
      // Create a new session with this prompt
      createSessionFromPalette(item);
      return;
    }

    if (item.type === "template") {
      // Pre-fill input with template, select placeholder for overtype
      const match = item.prompt.match(/\{[^}]+\}/);
      if (match) {
        msgInput.value = item.prompt;
        msgInput.focus();
        const start = item.prompt.indexOf(match[0]);
        msgInput.setSelectionRange(start, start + match[0].length);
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

4. Add the `createSessionFromPalette` function:

```javascript
  async function createSessionFromPalette(item) {
    // Templates from session list: go to new session view with pre-filled prompt
    if (item.type === "template") {
      showView("new");
      initialMsg.value = item.prompt;
      const match = item.prompt.match(/\{[^}]+\}/);
      if (match) {
        initialMsg.focus();
        const start = item.prompt.indexOf(match[0]);
        initialMsg.setSelectionRange(start, start + match[0].length);
      }
      return;
    }

    // Actions and recents: auto-create session with default/first repo
    try {
      const repos = await Warren.fetchRepos();
      const repoName = Object.keys(repos)[0];
      if (!repoName) {
        appendRawMsg("msg-error", "No repos configured");
        return;
      }
      const data = await Warren.createSession(repoName, item.prompt);
      openSession({ id: data.session_id, name: data.name, repo: data.repo });
    } catch (err) {
      appendRawMsg("msg-error", "Failed to create session");
    }
  }
```

5. Wire up the button handlers. Update the existing `btn-cmd` handler and add the new one:

```javascript
  document.getElementById("btn-cmd").addEventListener("click", () => openPalette(false));
  document.getElementById("btn-cmd-sessions").addEventListener("click", () => openPalette(true));
```

**Step 4: Verify manually**

Open creation in a browser:
- Session list view shows `[+ NEW]` and `[CMD]` side by side
- Tapping CMD from sessions opens the palette
- Selecting an action auto-creates a session and opens chat
- Selecting a template navigates to new session view with prompt pre-filled
- CMD from chat still works as before (sends to current session)

**Step 5: Commit**

```bash
git add creation/index.html creation/css/styles.css creation/js/app.js
git commit -m "feat: command palette accessible from session list for zero-typing actions"
```

---

### Task 7: Final verification

**Step 1: Run full test suite and lint**

```bash
cd server && uv run ruff check src/ tests/
cd server && uv run pytest tests/ -v
```

Expected: all pass, lint clean.

**Step 2: Verify no regressions in existing functionality**

Check that:
- Existing session creation with name still works (server accepts `name: null`)
- Sessions list, chat, SSE streaming all work
- Command palette in chat still works
- Admin endpoints still work

**Step 3: Commit any fixes if needed, then push**

```bash
git push origin main
```
