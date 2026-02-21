# R1 Workflow Engine Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add structured multi-step workflows to the R1 Creation UI — template-based or agent-planned — with real-time step progress rendering on the 240x282 screen.

**Architecture:** Workflows are structured prompts composed from template steps in `config.yaml`. Step progress is a text convention (`[STEP:n/total:status]`) embedded in regular `send_message` calls, parsed client-side. No new backend infrastructure, IPC types, or MCP tools needed.

**Tech Stack:** Python (FastAPI/Pydantic), vanilla JS (R1 Creation), CSS, YAML config

---

### Task 1: Add Workflow Config Model

**Files:**
- Modify: `server/src/warren/config.py:29-43`
- Test: `server/tests/test_config.py` (create)

**Step 1: Write the test**

Create `server/tests/test_config.py`:

```python
import pytest
from warren.config import WarrenConfig, WorkflowConfig


def test_workflow_config_from_yaml():
    data = {
        "workflows": {
            "deploy": {
                "label": "Deploy",
                "steps": [
                    "Pull latest from main",
                    "Run the test suite",
                    "Push to production",
                ],
            },
            "pr-review": {
                "label": "Review PR",
                "input": "pr_url",
                "steps": [
                    "Fetch the PR diff",
                    "Review for bugs and style",
                ],
            },
        }
    }
    config = WarrenConfig(**data)
    assert len(config.workflows) == 2
    assert config.workflows["deploy"].label == "Deploy"
    assert len(config.workflows["deploy"].steps) == 3
    assert config.workflows["deploy"].input is None
    assert config.workflows["pr-review"].input == "pr_url"


def test_workflow_config_defaults_empty():
    config = WarrenConfig()
    assert config.workflows == {}
```

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: FAIL — `WorkflowConfig` not defined

**Step 3: Write minimal implementation**

In `server/src/warren/config.py`, add before `CommandsConfig`:

```python
class WorkflowConfig(BaseModel):
    label: str
    steps: list[str]
    input: str | None = None
```

Add to `WarrenConfig`:

```python
workflows: dict[str, WorkflowConfig] = {}
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_config.py -v`
Expected: PASS

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`
Expected: Clean

**Step 6: Commit**

```bash
git add server/src/warren/config.py server/tests/test_config.py
git commit -m "feat: add WorkflowConfig model to config"
```

---

### Task 2: Expose Workflows in Commands Endpoint

**Files:**
- Modify: `server/src/warren/app.py:313-321` (the `list_commands` endpoint)
- Modify: `server/tests/test_app.py`

**Step 1: Write the test**

Add to `server/tests/test_app.py` in the appropriate test class (or create one):

```python
@pytest.mark.asyncio
async def test_commands_include_workflows(client, app):
    app.state.config.workflows = {
        "deploy": WorkflowConfig(
            label="Deploy",
            steps=["Pull latest", "Run tests", "Push"],
        ),
    }
    resp = await client.get("/commands", headers=auth_headers())
    assert resp.status_code == 200
    data = resp.json()
    assert "workflows" in data
    assert len(data["workflows"]) == 1
    wf = data["workflows"][0]
    assert wf["name"] == "deploy"
    assert wf["label"] == "Deploy"
    assert wf["steps"] == ["Pull latest", "Run tests", "Push"]
    assert wf["input"] is None
```

Import `WorkflowConfig` at the top of the test file.

**Step 2: Run test to verify it fails**

Run: `cd server && uv run pytest tests/test_app.py::TestClassName::test_commands_include_workflows -v`
Expected: FAIL — no `workflows` key in response

**Step 3: Modify the endpoint**

In `app.py`, modify the `list_commands` endpoint to include workflows:

```python
@app.get("/commands")
async def list_commands(request: Request, _token: str = Depends(require_auth)):
    config = request.app.state.config
    return {
        "actions": [{"label": a.label, "prompt": a.prompt} for a in config.commands.actions],
        "templates": [
            {"label": t.label, "prompt": t.prompt} for t in config.commands.templates
        ],
        "workflows": [
            {
                "name": name,
                "label": wf.label,
                "steps": wf.steps,
                "input": wf.input,
            }
            for name, wf in config.workflows.items()
        ],
    }
```

**Step 4: Run test to verify it passes**

Run: `cd server && uv run pytest tests/test_app.py -v`
Expected: PASS (all existing tests still pass too)

**Step 5: Lint**

Run: `cd server && uv run ruff check src/ tests/`

**Step 6: Commit**

```bash
git add server/src/warren/app.py server/tests/test_app.py
git commit -m "feat: expose workflows in /commands endpoint"
```

---

### Task 3: Parse Step Progress in Chat Messages

**Files:**
- Modify: `creation/js/app.js:279-325` (the `handleEvent` function)

This is the core UI change. When a `text` event contains `[STEP:n/total:status]` lines, we extract them and update a step tracker instead of rendering them as regular chat messages.

**Step 1: Add step state and parser**

At the top of the IIFE in `app.js` (after the existing state declarations around line 14), add:

```javascript
let workflowSteps = []; // [{index, total, status, text}]
```

Add a parser function after the `esc()` helper (around line 45):

```javascript
/** Parse [STEP:n/total:status] lines from a message, return {steps, rest}. */
function parseSteps(text) {
  const stepRegex = /^\[STEP:(\d+)\/(\d+):(pending|running|done|failed)\]\s*(.*)$/;
  const lines = text.split('\n');
  const steps = [];
  const rest = [];
  for (const line of lines) {
    const m = line.match(stepRegex);
    if (m) {
      steps.push({ index: parseInt(m[1]), total: parseInt(m[2]), status: m[3], text: m[4] });
    } else if (line.trim()) {
      rest.push(line);
    }
  }
  return { steps, rest: rest.join('\n') };
}
```

**Step 2: Modify handleEvent to detect steps**

In `handleEvent`, modify the `"text"` case (line 281-283):

```javascript
case "text": {
  flushToolBuffer();
  const { steps, rest } = parseSteps(event.content);
  if (steps.length > 0) {
    workflowSteps = steps;
    renderStepProgress();
  }
  if (rest) {
    appendTruncatedMsg("msg-text", rest);
  }
  break;
}
```

**Step 3: Add renderStepProgress function**

After the `handleEvent` function, add:

```javascript
function renderStepProgress() {
  let container = document.getElementById("step-progress");
  if (!container) return;
  container.textContent = "";
  if (workflowSteps.length === 0) {
    container.classList.add("hidden");
    return;
  }
  container.classList.remove("hidden");
  workflowSteps.forEach((step) => {
    const el = document.createElement("div");
    el.className = "step-item step-" + step.status;
    const icon = step.status === "done" ? "*"
      : step.status === "running" ? ">"
      : step.status === "failed" ? "!"
      : "o";
    el.textContent = icon + " " + step.text;
    container.appendChild(el);
  });
}
```

**Step 4: Clear steps when opening a new session**

In `openSession` (line 192), add `workflowSteps = [];` after clearing chat:

```javascript
async function openSession(session) {
  currentSessionId = session.id;
  chatTitle.textContent = session.name;
  chatMessages.textContent = "";
  workflowSteps = [];
  // ...
```

Also call `renderStepProgress()` after loading message history (line 212), so steps from history are displayed.

**Step 5: Test manually**

No automated test for UI parsing, but verify by:
- Deploy and send a message containing `[STEP:1/3:done] Pulled latest\n[STEP:2/3:running] Running tests\n[STEP:3/3:pending] Push to prod`
- The step header should appear with done/running/pending indicators

**Step 6: Commit**

```bash
git add creation/js/app.js
git commit -m "feat: parse [STEP:] progress from chat messages"
```

---

### Task 4: Step Progress UI (HTML + CSS)

**Files:**
- Modify: `creation/index.html:27-42` (chat view)
- Modify: `creation/css/styles.css` (add step styles)

**Step 1: Add step progress container to chat view**

In `creation/index.html`, add a `step-progress` div between the chat header and chat messages. Replace the chat view section (lines 27-42):

```html
<!-- Chat View -->
<div id="view-chat" class="view">
  <div class="header">
    <button id="btn-back" class="btn-back">&lt;-</button>
    <span id="chat-title" class="title"></span>
    <button id="btn-stop" class="btn-stop hidden">[STOP]</button>
    <span id="chat-status" class="dot dot-green"></span>
  </div>
  <div id="step-progress" class="step-progress hidden"></div>
  <div id="chat-messages" class="scroll-area"></div>
  <div class="footer">
    <div id="ptt-indicator" class="ptt hidden">Listening...</div>
    <div class="chat-input-row">
      <input id="msg-input" type="text" placeholder="> _" class="msg-input">
      <button id="btn-cmd" class="btn-cmd">[CMD]</button>
    </div>
  </div>
</div>
```

**Step 2: Add CSS for step progress**

Append to `creation/css/styles.css`:

```css
/* Workflow step progress */
.step-progress {
  padding: 4px 8px;
  border-bottom: 1px solid #0a6e0a;
  max-height: 80px;
  overflow-y: auto;
}

.step-progress.hidden {
  display: none;
}

.step-progress::-webkit-scrollbar {
  display: none;
}

.step-item {
  font-size: 10px;
  padding: 1px 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.step-done {
  color: #0a6e0a;
}

.step-running {
  color: #33ff33;
  text-shadow: 0 0 6px rgba(51, 255, 51, 0.5);
}

.step-pending {
  color: #0a4e0a;
}

.step-failed {
  color: #ff3333;
  text-shadow: 0 0 4px rgba(255, 51, 51, 0.3);
}
```

**Step 3: Verify HTML renders**

Load the creation in a browser. The step-progress div should be hidden by default. When steps are received via SSE, they should appear between the header and messages.

**Step 4: Commit**

```bash
git add creation/index.html creation/css/styles.css
git commit -m "feat: step progress header UI in chat view"
```

---

### Task 5: Workflow Category in Command Palette

**Files:**
- Modify: `creation/js/app.js:475-548` (the `openPalette` function)

**Step 1: Add workflow items to palette**

In `openPalette()`, after the Templates section (line 520) and before the Recents section (line 522), add a Workflows section:

```javascript
// Workflows
if (cmds.workflows && cmds.workflows.length > 0) {
  const header = document.createElement("div");
  header.className = "palette-section";
  header.textContent = "WORKFLOWS";
  paletteList.appendChild(header);

  cmds.workflows.forEach((w) => {
    paletteItems.push({
      type: "workflow",
      label: w.label,
      steps: w.steps,
      input: w.input,
      name: w.name,
    });
    const el = document.createElement("div");
    el.className = "palette-item";
    el.textContent = w.label;
    el.addEventListener("click", () => selectPaletteItem(paletteItems.length - 1));
    paletteList.appendChild(el);
  });
}
```

**Step 2: Handle workflow selection in selectPaletteItem**

In `selectPaletteItem()` (line 566), add handling for the `workflow` type. Before the existing `if (item.type === "template")` block (line 576):

```javascript
if (item.type === "workflow") {
  if (item.input) {
    // Workflow needs user input — prefill msg input with placeholder
    msgInput.value = "";
    msgInput.placeholder = item.input + "...";
    msgInput.dataset.workflowSteps = JSON.stringify(item.steps);
    msgInput.dataset.workflowName = item.name;
    msgInput.focus();
  } else {
    // No input needed — compose and send immediately
    const prompt = composeWorkflowPrompt(item.steps);
    msgInput.value = prompt;
    sendMsg();
  }
  return;
}
```

**Step 3: Handle workflow selection from sessions view**

In `createSessionFromPalette()` (line 595), add handling for workflows before the existing try block:

```javascript
if (item.type === "workflow") {
  if (item.input) {
    // Go to new session view with workflow context
    showView("new");
    initialMsg.value = "";
    initialMsg.placeholder = item.input + "...";
    initialMsg.dataset.workflowSteps = JSON.stringify(item.steps);
    initialMsg.dataset.workflowName = item.name;
    initialMsg.focus();
  } else {
    // Create session with composed workflow prompt
    try {
      let repoName = "";
      if (backendType !== "nanoclaw") {
        const repos = await Warren.fetchRepos();
        repoName = Object.keys(repos)[0];
        if (!repoName) { appendRawMsg("msg-error", "No repos configured"); return; }
      }
      const prompt = composeWorkflowPrompt(item.steps);
      const data = await Warren.createSession(repoName, prompt);
      openSession({ id: data.session_id, name: data.name, repo: data.repo });
    } catch (err) {
      appendRawMsg("msg-error", "Failed to create session");
    }
  }
  return;
}
```

**Step 4: Add composeWorkflowPrompt helper**

Add this helper function near the other helpers (after `parseSteps`):

```javascript
function composeWorkflowPrompt(steps) {
  const preamble = "Execute this workflow step by step. After completing each step, report progress using the format: [STEP:n/total:status] description (status: pending, running, done, failed). Stop on failure and report the error.\n\nSteps:";
  const numbered = steps.map((s, i) => (i + 1) + ". " + s).join("\n");
  return preamble + "\n" + numbered;
}
```

**Step 5: Handle sendMsg for workflows with input**

In `sendMsg()` (line 625), check if the input has workflow context and compose the prompt:

After `const text = msgInput.value.trim();` and before `if (!text || !currentSessionId) return;`, add:

```javascript
const wfSteps = msgInput.dataset.workflowSteps;
if (wfSteps) {
  const steps = JSON.parse(wfSteps);
  const prompt = composeWorkflowPrompt(steps).replace('{' + (msgInput.dataset.workflowInput || 'input') + '}', text);
  msgInput.dataset.workflowSteps = "";
  msgInput.dataset.workflowName = "";
  msgInput.placeholder = "> _";
  msgInput.value = prompt + "\n\nInput: " + text;
}
```

Actually, simpler approach — when the user provides input, prepend it to the workflow prompt:

```javascript
const wfSteps = msgInput.dataset.workflowSteps;
if (wfSteps) {
  const steps = JSON.parse(wfSteps);
  msgInput.value = composeWorkflowPrompt(steps) + "\n\nInput: " + text;
  delete msgInput.dataset.workflowSteps;
  delete msgInput.dataset.workflowName;
  msgInput.placeholder = "> _";
}
```

**Step 6: Commit**

```bash
git add creation/js/app.js
git commit -m "feat: workflow category in command palette + launcher"
```

---

### Task 6: Agent Step Reporting Convention

**Files:**
- Create: `nanoclaw/container/skills/workflow-steps/SKILL.md`

This skill teaches the agent the step reporting convention. It's loaded when the agent is running inside NanoClaw containers.

**Step 1: Create the skill file**

```markdown
---
name: workflow-steps
description: Report step-by-step progress for multi-step workflows. Use when executing a workflow with numbered steps, or when you plan and execute a multi-step task.
---

# Workflow Step Progress

When executing multi-step work, report progress after each step using the `send_message` tool with this format:

```
[STEP:1/4:done] Pulled latest from main
[STEP:2/4:running] Running test suite
[STEP:3/4:pending] Push to production
[STEP:4/4:pending] Report deploy status
```

## Format

`[STEP:{current}/{total}:{status}] {description}`

**Statuses:** `pending`, `running`, `done`, `failed`

## Rules

- Send ALL steps in every progress update (not just the current one)
- Mark completed steps as `done`, current step as `running`, future steps as `pending`
- On failure: mark the step as `failed`, stop execution, describe the error
- Send progress via `send_message` after each step completes
- You can include additional text after the step block — it renders as normal chat

## Example: Success

```
[STEP:1/3:done] Cloned repository
[STEP:2/3:done] Tests passed (142/142)
[STEP:3/3:running] Creating pull request
```

## Example: Failure

```
[STEP:1/3:done] Cloned repository
[STEP:2/3:failed] Tests failed: 3 errors in auth module
[STEP:3/3:pending] Create pull request

Test failures:
- test_login_redirect: AssertionError
- test_token_refresh: TimeoutError
- test_logout: 404 response
```

## Agent-Planned Workflows

When a user gives you a complex task without predefined steps, you can plan your own steps and report them the same way. Create your step list, then report progress as you execute.
```

**Step 2: Verify skill is loadable**

Run: `ls -la nanoclaw/container/skills/workflow-steps/SKILL.md`
Expected: File exists with correct content

**Step 3: Commit**

```bash
git add nanoclaw/container/skills/workflow-steps/SKILL.md
git commit -m "feat: add workflow-steps skill for agent step reporting"
```

---

### Task 7: Add Sample Workflows to Config

**Files:**
- Modify: `server/src/warren/config.py` (no changes needed — model already supports it)
- Note: No `config.yaml` exists in repo (it's deployment-specific)

This task documents the sample config and verifies the end-to-end flow works.

**Step 1: Add sample workflows to config documentation**

Update the `CLAUDE.md` deploy section or the design doc with example config:

```yaml
workflows:
  deploy:
    label: "Deploy"
    steps:
      - "Pull latest from main"
      - "Run the test suite"
      - "If tests pass, push to production"
      - "Report deploy status"
  pr-review:
    label: "Review PR"
    input: "pr_url"
    steps:
      - "Fetch the PR diff and description"
      - "Review for bugs, security issues, and style"
      - "Post a summary of findings"
  run-tests:
    label: "Run Tests"
    steps:
      - "Run the full test suite"
      - "Report pass/fail counts and any failures"
```

**Step 2: Run full test suite**

Run: `cd server && uv run pytest tests/ -v`
Expected: All tests pass

**Step 3: Build nanoclaw**

Run: `cd nanoclaw && npm run build`
Expected: Clean compilation

**Step 4: Commit**

```bash
git add -A
git commit -m "feat: R1 workflow engine — complete implementation"
```

---

## Verification Checklist

1. `cd server && uv run ruff check src/ tests/` — lint clean
2. `cd server && uv run pytest tests/ -v` — all tests pass
3. `cd nanoclaw && npm run build` — compiles clean
4. Deploy and open R1:
   - Command palette shows WORKFLOWS section
   - Tap a workflow → creates session with composed prompt
   - Agent sends `[STEP:...]` messages → step header appears
   - Failed step shows red, agent stops
   - User can type to intervene or tap [STOP]
5. Agent-planned workflows: ask agent a complex task → it uses workflow-steps skill to report steps in same format
