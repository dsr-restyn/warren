# Agent Progress Stream Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Stream tool activity from agent containers to the R1 UI as compact one-liners so the user sees real-time progress instead of silence.

**Architecture:** Extend the existing stdout-markers → container-runner → callback → SSE pipeline. The agent-runner emits progress events for each tool_use block. NanoClaw forwards them via the Warren callback. Warren puts them on the SSE queue. The R1 UI renders them as compact one-liners.

**Tech Stack:** TypeScript (agent-runner, NanoClaw), Python/FastAPI (Warren), vanilla JS (R1 UI)

---

### Task 1: Add progress output to agent-runner

The agent-runner message loop currently only emits `result` messages via `writeOutput()`. We add progress events for `tool_use` content blocks.

**Files:**
- Modify: `nanoclaw/container/agent-runner/src/index.ts:33-38` (ContainerOutput type)
- Modify: `nanoclaw/container/agent-runner/src/index.ts:111-115` (writeOutput function)
- Modify: `nanoclaw/container/agent-runner/src/index.ts:457-486` (message loop)

**Step 1: Extend the output types**

Change the `ContainerOutput` interface and add a `ProgressEvent` type. Update `writeOutput` to accept both:

```typescript
// Replace the existing ContainerOutput (line 33-38) with:
interface ContainerResult {
  type: 'result';
  status: 'success' | 'error';
  result: string | null;
  newSessionId?: string;
  error?: string;
}

interface ContainerProgress {
  type: 'progress';
  tool: string;
  summary: string;
}

type ContainerOutput = ContainerResult | ContainerProgress;
```

Update `writeOutput` — it already works since it just `JSON.stringify`s, but update the existing result writes to include `type: 'result'`:

```typescript
// In the result handler (line 480-484), change to:
writeOutput({
  type: 'result',
  status: 'success',
  result: textResult || null,
  newSessionId
});
```

Also update the error output at the bottom of `main()` (search for `writeOutput` with `status: 'error'`):

```typescript
writeOutput({
  type: 'result',
  status: 'error',
  result: null,
  error: `...`
});
```

**Step 2: Add tool summary helper**

Add a `summarizeTool` function before the message loop:

```typescript
function summarizeTool(toolName: string, input: Record<string, unknown>): string {
  switch (toolName) {
    case 'Read':
      return String(input.file_path || '').split('/').slice(-2).join('/');
    case 'Write':
    case 'Edit':
      return String(input.file_path || '').split('/').slice(-2).join('/');
    case 'Bash':
      return ('$ ' + String(input.command || '')).slice(0, 60);
    case 'Grep':
      return String(input.pattern || '');
    case 'Glob':
      return String(input.pattern || '');
    case 'WebSearch':
      return String(input.query || '');
    case 'WebFetch':
      return String(input.url || '').slice(0, 60);
    default:
      return toolName;
  }
}
```

**Step 3: Emit progress events in the message loop**

In the `for await` loop (after line 464, inside the `message.type === 'assistant'` block), add tool_use extraction:

```typescript
if (message.type === 'assistant' && 'uuid' in message) {
  lastAssistantUuid = (message as { uuid: string }).uuid;
  // Emit progress events for tool_use blocks
  const content = (message as { content?: Array<{ type: string; name?: string; input?: Record<string, unknown> }> }).content;
  if (content) {
    for (const block of content) {
      if (block.type === 'tool_use' && block.name) {
        writeOutput({
          type: 'progress',
          tool: block.name,
          summary: summarizeTool(block.name, block.input || {}),
        });
      }
    }
  }
}
```

**Step 4: Build and verify**

Run: `cd nanoclaw && npm run build`
Expected: Clean compile, no errors.

**Step 5: Commit**

```bash
cd nanoclaw
git add container/agent-runner/src/index.ts
git commit -m "feat: emit tool progress events from agent-runner"
```

---

### Task 2: Handle progress events in container-runner and NanoClaw

The container-runner parses stdout markers and calls `onOutput`. Currently it types the parsed JSON as `ContainerOutput` (the old shape). We need to handle the new discriminated union. The NanoClaw `onOutput` handler in `index.ts` needs to dispatch progress events to the channel.

**Files:**
- Modify: `nanoclaw/src/container-runner.ts:83-99` (ContainerOutput type)
- Modify: `nanoclaw/src/container-runner.ts:373-383` (streaming output parsing)
- Modify: `nanoclaw/src/index.ts:189-207` (onOutput handler)
- Modify: `nanoclaw/src/channels/warren.ts:41-51` (add sendProgress)
- Modify: `nanoclaw/src/types.ts:81-90` (Channel interface)

**Step 1: Update ContainerOutput type in container-runner.ts**

Replace the existing `ContainerOutput` interface (around line 93):

```typescript
export interface ContainerResult {
  type: 'result';
  status: 'success' | 'error';
  result: string | null;
  newSessionId?: string;
  error?: string;
}

export interface ContainerProgress {
  type: 'progress';
  tool: string;
  summary: string;
}

export type ContainerOutput = ContainerResult | ContainerProgress;
```

Update the `runContainerAgent` return type and final output parsing to handle both types. In the streaming parser (line 374), `parsed` is already generic JSON — it will have `type: 'progress'` or `type: 'result'`. The `newSessionId` extraction (line 375-377) should only run for result events:

```typescript
const parsed: ContainerOutput = JSON.parse(jsonStr);
if (parsed.type === 'result' && parsed.newSessionId) {
  newSessionId = parsed.newSessionId;
}
```

Note: if `type` is missing (backwards compat with old agent images), treat as result.

**Step 2: Add sendProgress to Channel interface and WarrenChannel**

In `nanoclaw/src/types.ts`, add to the Channel interface:

```typescript
export interface Channel {
  // ... existing methods ...
  sendProgress?(jid: string, tool: string, summary: string): Promise<void>;
}
```

In `nanoclaw/src/channels/warren.ts`, add the method:

```typescript
async sendProgress(jid: string, tool: string, summary: string): Promise<void> {
  const sessionId = jid.replace('warren:', '');
  const resp = await fetch(this.callbackUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, type: 'tool', tool, summary }),
  });
  if (!resp.ok) {
    throw new Error(`Warren callback failed: ${resp.status}`);
  }
}
```

**Step 3: Dispatch progress events in NanoClaw's onOutput handler**

In `nanoclaw/src/index.ts`, update the `onOutput` callback (line 189-207):

```typescript
const output = await runAgent(group, prompt, chatJid, async (result) => {
  if (result.type === 'progress') {
    // Forward tool activity to the user in real-time
    await channel.sendProgress?.(chatJid, result.tool, result.summary);
    return;
  }
  // Existing result handling (unchanged)
  if (result.result) {
    const raw = typeof result.result === 'string' ? result.result : JSON.stringify(result.result);
    const text = raw.replace(/<internal>[\s\S]*?<\/internal>/g, '').trim();
    logger.info({ group: group.name }, `Agent output: ${raw.slice(0, 200)}`);
    if (text) {
      await channel.sendMessage(chatJid, text);
      outputSentToUser = true;
    }
    resetIdleTimer();
  }

  if (result.status === 'error') {
    hadError = true;
  }
});
```

Note: We need to handle `result.status` and `result.result` only for result-type events. Since the old `ContainerOutput` didn't have `type`, access `result.status` only when `result.type !== 'progress'` (or `result.type === 'result'` or `type` is undefined for backwards compat).

**Step 4: Build and verify**

Run: `cd nanoclaw && npm run build`
Expected: Clean compile.

**Step 5: Commit**

```bash
cd nanoclaw
git add src/container-runner.ts src/index.ts src/channels/warren.ts src/types.ts
git commit -m "feat: forward tool progress events through NanoClaw pipeline"
```

---

### Task 3: Handle tool events in Warren's callback endpoint

Warren's callback handler needs to recognize `type: "tool"` and put it on the SSE queue.

**Files:**
- Modify: `warren/server/src/warren/app.py:620-638` (nanoclaw_callback)

**Step 1: Add tool event handling**

In the `nanoclaw_callback` function, add a case for tool events:

```python
@app.post("/internal/nanoclaw/callback")
async def nanoclaw_callback(request: Request):
    body = await request.json()
    session_id = body.get("session_id")
    text = body.get("text", "")
    event_type = body.get("type", "text")

    queues: dict[str, asyncio.Queue] = request.app.state.event_queues
    queue = queues.get(session_id)
    if queue:
        if event_type == "result":
            await queue.put({
                "type": "result",
                "summary": text,
                "session_id": body.get("nanoclaw_session_id", ""),
            })
        elif event_type == "tool":
            await queue.put({
                "type": "tool",
                "tool": body.get("tool", ""),
                "summary": body.get("summary", ""),
            })
        else:
            await queue.put({"type": "text", "content": text})
    return {"status": "ok"}
```

**Step 2: Verify lint passes**

Run: `cd server && uv run ruff check src/`
Expected: No errors.

**Step 3: Run tests**

Run: `cd server && uv run pytest tests/ -v`
Expected: All existing tests pass.

**Step 4: Commit**

```bash
cd warren
git add server/src/warren/app.py
git commit -m "feat: handle tool progress events in nanoclaw callback"
```

---

### Task 4: Update R1 UI tool rendering

The R1 UI already has a `case "tool"` handler, but it buffers tools and shows summaries like "3 tools: Read, Bash, Grep". We change it to render immediate compact one-liners using the `summary` field from the new event format.

**Files:**
- Modify: `warren/creation/js/app.js:264-279` (handleEvent tool case)

**Step 1: Update the tool event handler**

Replace the existing `case "tool"` block in `handleEvent`:

```javascript
case "tool": {
  // Show compact one-liner for each tool use
  const summary = event.summary
    ? event.tool + " " + event.summary
    : event.tool || event.action || "working";
  appendRawMsg("msg-tool", summary);
  break;
}
```

This removes the debounce buffer — each tool event renders immediately. The existing `msg-tool` CSS already handles the styling (green, 10px, `[TOOL]` prefix).

Also remove the now-unused `toolBuffer`, `toolFlushTimer`, and `flushToolBuffer` references. Search for all calls to `flushToolBuffer()` in other cases (`text`, `result`, `status`, `error`) and remove them since there's no longer a buffer to flush.

Actually, keep `flushToolBuffer` as a no-op for safety — the DirectAdapter path (non-nanoclaw) might still use the old format:

```javascript
let toolBuffer = [];
let toolFlushTimer;
function flushToolBuffer() {
  if (toolBuffer.length === 0) return;
  if (toolBuffer.length === 1) {
    appendRawMsg("msg-tool", toolBuffer[0]);
  } else {
    // ... existing group rendering ...
  }
  toolBuffer = [];
}
```

Keep `flushToolBuffer` calls in other cases. The tool case itself just renders directly when `event.summary` exists (NanoClaw path), or falls back to the old buffer behavior otherwise:

```javascript
case "tool": {
  if (event.summary !== undefined) {
    // NanoClaw path: immediate one-liner
    flushToolBuffer();
    const label = event.tool + " " + event.summary;
    appendRawMsg("msg-tool", label);
  } else {
    // Direct adapter path: buffer and batch
    const label = event.file
      ? event.action + " " + event.file
      : event.cmd
      ? "$ " + event.cmd
      : event.action;
    toolBuffer.push(label);
    clearTimeout(toolFlushTimer);
    toolFlushTimer = setTimeout(flushToolBuffer, 300);
  }
  break;
}
```

**Step 2: Commit**

```bash
cd warren
git add creation/js/app.js
git commit -m "feat: render tool progress as immediate one-liners in R1 UI"
```

---

### Task 5: Verify auto-memory

Verify that Claude Code's auto-memory works inside agent containers. The settings are already configured (`CLAUDE_CODE_DISABLE_AUTO_MEMORY: '0'`), the `.claude` directory persists on the volume, and `settingSources: ['project', 'user']` is set.

**Files:**
- Check: `nanoclaw/src/container-runner.ts:124-140` (settings.json written to .claude)
- Check: Volume mount at `/home/node/.claude`

**Step 1: Test auto-memory**

Start a Warren session and ask the agent: "Remember that I prefer TypeScript over JavaScript for new code." End the session. Start a new session and ask: "What are my preferences?" If the agent remembers, auto-memory works.

**Step 2: If auto-memory doesn't work, check paths**

The SDK writes memory to `~/.claude/projects/<cwd-path>/memory/MEMORY.md`. Inside the container, cwd is `/workspace/group`, so the memory file would be at `/home/node/.claude/projects/-workspace-group/memory/MEMORY.md`. Verify this file exists on the volume after a session.

If the file doesn't exist, the `query()` SDK might not support auto-memory. In that case, we'd need to investigate the SDK docs or add a manual memory mechanism. Document findings either way.

**Step 3: Commit (if changes needed)**

```bash
cd nanoclaw
git add <any changed files>
git commit -m "fix: ensure auto-memory works in agent containers"
```

---

### Task 6: Integration test — end to end

Deploy and verify the full pipeline works.

**Step 1: Push both repos**

```bash
cd nanoclaw && git push origin main
cd warren && git -C nanoclaw pull origin main && git add nanoclaw && git commit -m "chore: update nanoclaw submodule" && git push origin main
```

**Step 2: Redeploy via Dokploy**

Trigger a redeploy. Watch the nanoclaw logs for the `DinD volume mapping detected` message to confirm startup.

**Step 3: Test tool activity stream**

Start a new Warren session. Send a prompt that triggers multiple tools, e.g.: "Read the README.md in this workspace and summarize it."

Expected in R1 UI:
```
[TOOL] Read README.md
[assistant response text]
```

**Step 4: Test rapid tool sequences**

Send: "Search for all TypeScript files and count the lines in each."

Expected: Multiple `[TOOL]` one-liners scroll by in real time, followed by the result.

**Step 5: Verify no regressions**

- Text messages still render correctly
- Results still show with `msg-result` styling
- Status dot still updates (working → waiting)
- Sessions still persist and can be reopened
