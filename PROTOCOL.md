# Warren Agent Proxy Protocol

Warren acts as a high-performance, general-purpose proxy layer bridging user interactions from a **Rabbit R1** (via Voice PTT or its 240x282 Creation WebView) to **arbitrary personal AI agents** (running on your home lab, VPS, local machine, etc.).

By default, Warren decouples itself from any specific agent implementation (like Claude Code) by exposing a bidirectional, real-time, NAT-friendly **WebSocket Proxy Protocol**.

---

## 🏗️ Architecture

```
                                      ┌──────────────┐
                                      │  Rabbit R1   │
                                      └──────┬───────┘
                                             │ (Voice/SSE)
                                             ▼
                                      ┌──────────────┐
                                      │    Warren    │
                                      │ (Proxy VPS)  │
                                      └──────┬───────┘
                                             │ (WebSocket Server)
                                             ▼
                                      ┌──────────────┐
                                      │Personal Agent│
                                      │ (Home Lab)   │
                                      └──────────────┘
```

Because the **Personal Agent** connects to **Warren** as a WebSocket client, your agent can reside securely behind NAT, firewalls, or dynamic home IP addresses without exposing any public web servers or webhooks.

---

## 🔌 Connection details

* **Endpoint URL:** `ws://<your-warren-host>:<port>/api/agent/ws` (or `wss://` behind secure proxies).
* **Authentication:** Provide either:
  1. A `token` query parameter: `?token=YOUR_WARREN_INTERNAL_SECRET`
  2. An `Authorization` header: `Authorization: Bearer YOUR_WARREN_INTERNAL_SECRET`

---

## 📥 Incoming Messages (Warren ➔ Agent)

When a user initiates an action or sends a message, Warren serializes the interaction and pushes it over the WebSocket as a JSON object:

```json
{
  "kind": "new_session" | "user_message" | "cancel",
  "session_id": "string",
  "payload": {
    "message": "string",
    "repo_path": "string",
    "model": "string",
    "append_system_prompt": "string"
  }
}
```

### Event Types
* **`new_session`**: Triggered when a new chat session is initiated.
* **`user_message`**: Triggered when a message is added to an existing session.
* **`cancel`**: Sent when the user taps the **[STOP]** button on their R1 screen to interrupt the agent's current task.

---

## 📤 Outgoing Events (Agent ➔ Warren)

The agent streams its progress, text tokens, status indicators, and tool executions back to Warren using JSON frames. Warren proxies these directly to the Rabbit R1:

```json
{
  "kind": "text" | "tool" | "result" | "status" | "error" | "typing",
  "session_id": "string",
  "data": {
    "type": "text" | "tool" | "result" | "status" | "error" | "typing",
    "...": "fields mapping to type"
  }
}
```

### Event Payload Schema

#### 1. Streaming Text Response (`kind: "text"`)
Streams the assistant's verbal or terminal text response:
```json
{
  "kind": "text",
  "session_id": "session-xyz",
  "data": {
    "type": "text",
    "content": "This is a stream of text... "
  }
}
```

#### 2. Tool Execution Log (`kind: "tool"`)
Logs tool-execution output to the R1 terminal monitor:
```json
{
  "kind": "tool",
  "session_id": "session-xyz",
  "data": {
    "type": "tool",
    "tool": "run_tests",
    "summary": "running unit tests..."
  }
}
```

#### 3. Agent Status (`kind: "status"`)
Controls the connection dot state and controls on the R1:
```json
{
  "kind": "status",
  "session_id": "session-xyz",
  "data": {
    "type": "status",
    "state": "working" | "active" | "waiting" | "done" | "error"
  }
}
```
* `working`: Shows a yellow status dot on the R1 (indicates background agent calculation/tool execution).
* `waiting`: Shows a green status dot (indicates agent is idling/awaiting user input).
* `error`: Shows a red status dot.

#### 4. Final Task Result (`kind: "result"`)
Signals the final resolution/summary of a task:
```json
{
  "kind": "result",
  "session_id": "session-xyz",
  "data": {
    "type": "result",
    "summary": "Completed the refactoring successfully!"
  }
}
```

#### 5. Errors (`kind: "error"`)
Pushes exception logs to the screen:
```json
{
  "kind": "error",
  "session_id": "session-xyz",
  "data": {
    "type": "error",
    "message": "Failed to connect to database"
  }
}
```

#### 6. Typing Indicator (`kind: "typing"`)
Provides visual feedback that the agent is actively preparing a response:
```json
{
  "kind": "typing",
  "session_id": "session-xyz",
  "data": {
    "type": "typing",
    "is_typing": true
  }
}
```

---

## 📈 Step-by-Step Progress Tracking

To leverage the Rabbit R1 Creation's built-in step progress visualization (the checklist under the status indicator), format progress logs in your `text` content using the bracketed step format:

`[STEP:current_step/total_steps:status] Step description`

Where `status` can be `pending`, `running`, `done`, or `failed`.

### Example text block:
```
[STEP:1/3:done] Read codebase
[STEP:2/3:running] Apply edits
[STEP:3/3:pending] Verify build
```
When Warren receives this text block, it parses the bracketed meta-tags and updates the checklists dynamically on the R1 device screen.
- ---

## 🐋 Native Orca Integration (Zero-Hop Architecture)

If you are running **Orca** on your local machine or server, Warren can act as a **zero-hop native proxy**. In this setup, Warren connects directly to your live Orca runtime and pipes R1 voice/text inputs directly to active Orca terminals.

### ⚙️ How to Configure
Set the `WARREN_BACKEND` environment variable to `"orca"` (or configure `backend: orca` in `config.yaml`):
```bash
export WARREN_BACKEND="orca"
warren
```

### 🔁 How it works under the hood
1. When Warren starts, it automatically detects your computer's local Wi-Fi/network IP address and prints a pairing QR code right on your console.
2. Scan the QR code with your Rabbit R1 to pair it.
3. When you send a prompt from your R1:
   * Warren queries the running Orca runtime for active terminal sessions via `orca terminal list`.
   * If an active terminal exists (e.g. running your custom LLM or agent), Warren pipes your prompt into it using `orca terminal send`.
   * If no active terminals are found, Warren automatically spawns a fresh terminal in your active workspace: `orca terminal create --worktree active --title "R1 Workspace"`.
   * Warren reads the terminal stream back using `orca terminal read` and streams the text in real-time straight to your R1.
