# Agent Progress Stream & Auto-Memory Design

## Goal

Give the user real-time visibility into what the agent is doing (tool activity stream) and let the agent build persistent knowledge over time (auto-memory).

## Problem

1. **Silent work**: When the agent reads files, runs commands, or searches code, the user sees nothing until the final response arrives. On long tasks this feels like the agent is hung.
2. **No memory**: Each session starts from scratch. The agent doesn't learn user preferences or project patterns over time.

## Design

### Tool Activity Stream

**Approach:** Extend the existing result pipeline to also forward tool_use events. Every layer already exists — we widen what flows through it.

**Data flow:**

```
SDK query() yields assistant message with tool_use content blocks
  → agent-runner extracts tool name + input, formats compact summary
  → writeOutput({ type: "progress", tool, summary }) via stdout markers
  → container-runner parses markers in real-time, calls onOutput()
  → NanoClaw onOutput dispatches on type: progress → channel.sendProgress()
  → WarrenChannel POSTs { session_id, type: "tool", tool, summary }
  → Warren callback puts { type: "tool", tool, summary } on SSE queue
  → R1 UI handleEvent case "tool": renders compact one-liner
```

**Agent-runner changes:**

The message loop adds handling for `assistant` messages containing `tool_use` blocks:

```typescript
if (message.type === 'assistant') {
  for (const block of message.content) {
    if (block.type === 'tool_use') {
      const summary = summarizeTool(block.name, block.input);
      writeOutput({ type: 'progress', tool: block.name, summary });
    }
  }
}
```

Tool summary extraction per tool:
- `Read` → file path
- `Bash` → first ~40 chars of command
- `Write`/`Edit` → file path
- `Grep`/`Glob` → pattern
- `WebSearch`/`WebFetch` → query/URL
- Other → just the tool name

**Output protocol change:**

Currently `ContainerOutput` is `{ status, result, newSessionId }`. We introduce a discriminated union:

```typescript
type ContainerEvent =
  | { type: 'result'; status: 'success' | 'error'; result: string | null; newSessionId?: string }
  | { type: 'progress'; tool: string; summary: string };
```

The container-runner dispatches based on `type`. Progress events call a new callback; result events use the existing path.

**NanoClaw changes:**

The `onOutput` handler dispatches on event type:
- `type: 'progress'` → `channel.sendProgress(jid, tool, summary)`
- `type: 'result'` → existing `channel.sendMessage(jid, text)` path

`WarrenChannel` gets `sendProgress()` that POSTs to the same callback URL:
```json
{ "session_id": "abc", "type": "tool", "tool": "Read", "summary": "server/app.py" }
```

**Warren changes:**

The callback handler adds a case for `type: "tool"`:
```python
elif event_type == "tool":
    await queue.put({"type": "tool", "tool": body.get("tool"), "summary": body.get("summary")})
```

**R1 UI changes:**

Replace the tool-buffering approach with immediate one-liners:

```
Reading server/app.py
Running npm test
Searching for "handleEvent"
```

Styled as `msg-tool` — dimmer than assistant text, monospace, single line with `text-overflow: ellipsis` for the 240px R1 screen. No debounce, no batching. They scroll by like a build log.

### Auto-Memory

The agent container already has the prerequisites:
- `CLAUDE_CODE_DISABLE_AUTO_MEMORY: '0'` in settings.json
- Persistent `/home/node/.claude` mounted from the data volume
- `settingSources: ['project', 'user']` in SDK query options

The SDK should write to `~/.claude/projects/<path>/memory/MEMORY.md` and it persists across sessions via the volume mount. This is a verification task — confirm it works, fix path issues if not. No architectural changes needed.

## What This Does NOT Include

- Streaming text chunks (partial responses as they're written)
- Token usage or context size display
- Progress percentages or time estimates
- Claude's internal thinking/reasoning steps

These could be added later using the same pipeline, but are out of scope for this design.
