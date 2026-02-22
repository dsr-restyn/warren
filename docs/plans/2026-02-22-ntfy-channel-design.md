# ntfy.sh Outbound Channel for NanoClaw

**Date:** 2026-02-22
**Status:** Approved

## Problem

Warren users need push notifications on their phone/desktop when agents complete tasks, encounter errors, or finish scheduled jobs. The R1's built-in notification (beep + overlay) only works when the user is actively looking at the device.

## Solution

Add an outbound-only ntfy.sh channel to NanoClaw. ntfy.sh is a simple HTTP-based push notification service — just POST to a topic URL. The channel sits alongside WhatsApp and Warren in NanoClaw's channel array and receives all outbound messages.

## Architecture

New file: `nanoclaw/src/channels/ntfy.ts`

Implements the `Channel` interface:
- `sendMessage(jid, text)` — POST to `{serverUrl}/{topic}` with message body, title derived from group name, priority based on content
- `sendProgress(jid, tool, summary)` — POST tool progress as low-priority notification
- `connect()` / `disconnect()` — no-ops (stateless HTTP)
- `isConnected()` — always true
- `ownsJid()` — always false (outbound only, never claims inbound messages)

## Configuration

Environment variables:
- `NTFY_SERVER` — ntfy server URL (default: `https://ntfy.sh`)
- `NTFY_TOPIC` — topic name (required to enable channel)
- `NTFY_TOKEN` — auth token (optional, for protected topics)

## Notification Format

| Event | Title | Priority | Tags |
|-------|-------|----------|------|
| Agent completion | `Warren — {group}` | default (3) | `white_check_mark` |
| Error | `Warren — Error` | high (4) | `warning` |
| Scheduled task | `Warren — Task` | low (2) | `clock3` |
| Tool progress | `Warren — {tool}` | min (1) | `gear` |

Message body is the first 500 characters of the agent's response.

## Integration

In `src/index.ts`, add to channel initialization:
```typescript
if (process.env.NTFY_TOPIC) {
  channels.push(new NtfyChannel({
    serverUrl: process.env.NTFY_SERVER || 'https://ntfy.sh',
    topic: process.env.NTFY_TOPIC,
    token: process.env.NTFY_TOKEN,
  }));
}
```

In `docker-compose.yml`, add env vars to the nanoclaw service.

## What It Doesn't Do

- No inbound message handling
- No typing indicators
- No config fetch/update
- No message threading or reply tracking

## Testing

- Unit test: mock fetch, verify POST body/headers for each notification type
- Integration test: send to a test topic, verify receipt on ntfy.sh app
