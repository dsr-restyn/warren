# Warren: Command Palette, Notifications, STT Spike

**Date:** 2026-02-19
**Status:** Approved

## Problem

Using Warren on the R1 has two major friction points:
1. **Typing is painful** on the 240x282 screen — composing messages is slow
2. **No completion signal** — when Claude finishes a long task, you have to keep checking

Secondary: STT via the R1's built-in PTT side button would be the ideal input method, but it's unclear whether the R1 WebView grants mic access to creations.

## Design

### 1. Server: Commands Config + Endpoint

Add a `commands` section to `config.yaml`:

```yaml
commands:
  actions:
    - label: "RUN TESTS"
      prompt: "run the test suite and report results"
    - label: "GIT STATUS"
      prompt: "show git status and recent commits"
    - label: "REVIEW CODE"
      prompt: "review recent changes for issues"
    - label: "EXPLAIN"
      prompt: "explain what this codebase does at a high level"
  templates:
    - label: "FIX BUG"
      prompt: "fix the bug in {description}"
    - label: "ADD FEATURE"
      prompt: "add {feature} to {file_or_area}"
    - label: "REFACTOR"
      prompt: "refactor {target} to improve {goal}"
```

New endpoint: `GET /commands` — returns actions and templates from config. Authenticated with device token.

### 2. Server: Message History

Store user messages in SQLite for "recents" in the command palette.

```sql
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

- Insert on `POST /sessions` (initial prompt) and `POST /sessions/{id}/msg`
- New endpoint: `GET /history?limit=20` — returns last N user messages across all sessions
- Cross-session history is more useful than per-session for reuse

### 3. Completion Notification

When Claude finishes (`result` event), alert the user:

**Audio:** Web Audio API square wave beep at ~440Hz for 150ms. CRT-appropriate, no external files.

**Visual:** Full-screen overlay with "TASK COMPLETE" text, scanline effect, auto-fades after 2 seconds.

**Trigger guard:** Only fire if user hasn't typed in the last 5 seconds (avoid beeping on instant responses).

### 4. Command Palette UI

Full-screen overlay in chat view, opened via `[CMD]` button in the footer.

```
+----------------------+
| <- COMMANDS          |
+----------------------+
| > ACTIONS            |
|   RUN TESTS          |
|   GIT STATUS         |
|   REVIEW CODE        |
|   EXPLAIN            |
| > TEMPLATES          |
|   FIX BUG            |
|   ADD FEATURE        |
|   REFACTOR           |
| > RECENT             |
|   "fix the auth..."  |
|   "add logging..."   |
+----------------------+
```

- Scroll wheel navigates, side click selects
- Actions: send prompt immediately
- Templates: pre-fill text input with prompt, cursor at `{placeholder}`
- Recents: send immediately

### 5. STT Spike (Exploratory)

On long press start:
1. Try `navigator.mediaDevices.getUserMedia({audio: true})`
2. If granted: `MediaRecorder` captures audio, "RECORDING..." indicator shown
3. On long press end: stop, send blob to `POST /transcribe`
4. Server runs Whisper (OpenAI API initially), returns `{"text": "..."}`
5. Inject text into message input

If mic access denied: show error, stop pursuing. This spike determines feasibility.

## Decisions

- **Approach B (Server-Managed Commands)** chosen over client-only or full redesign
- Commands in config.yaml for customizability without frontend changes
- Cross-session history (not per-session) for maximum reuse
- Web Audio for notification sound (no external files)
- STT is a spike only — full implementation depends on R1 mic access results
