# Voice Channel Design

## Problem

The R1's `webkitSpeechRecognition` doesn't work in the Android WebView. The R1
natively supports OpenClaw-compatible voice gateways: hardware PTT button
triggers cloud STT, transcripts arrive over WebSocket as plain text, responses
go back over the same WS for native TTS. No audio processing needed on our end.

Currently, Warren only has one input path (HTTP from the Creation browser).
Voice adds a second path that shares the same sessions.

## Architecture

Warren becomes a protocol translator. Both input paths feed the same sessions
and adapter layer. NanoClaw doesn't know or care how the user is talking.

```
R1 Browser (Creation) ──HTTP/SSE──┐
                                   ├── Warren ──adapter──▶ NanoClaw
R1 PTT (Voice) ───────WebSocket───┘
```

Both paths read from the same event stream via a new pub/sub `SessionBus` that
replaces the current single-consumer `event_queues` dict.

## Components

### 1. SessionBus

**Problem:** `event_queues` is `dict[str, asyncio.Queue]` — one queue per
session, one consumer. Voice needs a second consumer on the same session.

**Solution:** `SessionBus` — publish/subscribe, multiple queues per session.

```
callback ──publish──▶ SessionBus ──▶ SSE subscriber queue
                                  ──▶ Voice WS subscriber queue
```

- SSE handler calls `bus.subscribe(session_id)`, gets its own queue
- Voice WS handler does the same
- Callback endpoint calls `bus.publish(session_id, event)` — all subscribers get it
- On disconnect, each handler calls `bus.unsubscribe()`

**File:** `server/src/warren/bus.py` (~40 lines)

### 2. Voice WebSocket Endpoint

**Path:** `/ws/voice` on Warren's existing port (4030).

Speaks a minimal subset of the OpenClaw protocol:

| Step | Direction | Message |
|------|-----------|---------|
| 1 | S→C | `connect.challenge` with random nonce |
| 2 | C→S | `connect` with `authToken` (device token) + nonce |
| 3 | S→C | `hello-ok` or `hello-error` |
| 4 | C→S | `chat.send` with `{message}` |
| 5 | S→C | `chat` with `state: "delta"` (streaming) |
| 6 | S→C | `chat` with `state: "final"` (done) |
| - | S→C | `tick` keepalive every 15s |

**Session binding:** Voice targets the device's most recently active
non-terminated session. If none exists, creates one with the first configured
repo when the first `chat.send` arrives.

**Event filtering:** Voice only sends `text` and `result` events as TTS.
Tool events and status updates are skipped (the user doesn't need to hear
"Running Bash: git status").

**File:** `server/src/warren/voice.py` (~200 lines)

### 3. Voice Pairing

Admin endpoint `GET /pair/voice/qr` generates a QR code in the format the R1
expects for gateway pairing:

```json
{
  "type": "clawdbot-gateway",
  "version": 1,
  "ips": ["<server_host>"],
  "port": 4030,
  "token": "<device_token>"
}
```

Reuses Warren's existing device token system. The token in the QR is a real
device token stored in the DB — same token used by Creation, same auth
middleware.

**Added to:** `server/src/warren/auth.py` (one function) and `app.py` (one route)

### 4. Config

Single new env var: `WARREN_VOICE_ENABLED` (default: `false`).

When disabled, the WS endpoint rejects connections with 403. When enabled,
accepts and runs the protocol.

No new ports — voice runs on Warren's existing port 4030. FastAPI handles
WebSocket upgrades natively.

## What Doesn't Change

- **NanoClaw:** Zero modifications. Doesn't know voice exists.
- **Creation UI:** Unchanged. Voice messages appear in shared sessions.
- **Adapter layer:** Voice calls the same `adapter.send()` as HTTP.
- **Auth:** Reuses device tokens. No new auth mechanism.
- **Docker networking:** No new ports. WS upgrade on existing port 4030.

## Event Flow

```
Voice (PTT press):
  R1 hardware STT ──▶ transcript text
  R1 WS client ──────▶ chat.send {message: "check the tests"}
  Warren voice.py ───▶ adapter.send(BackendMessage(kind="user_message",...))
  NanoClaw ──────────▶ runs agent, streams callbacks
  Warren callback ───▶ bus.publish(session_id, {type:"text", content:"..."})
  bus ───────────────▶ SSE queue (Creation sees it)
                     ▶ Voice WS queue (voice.py sends chat delta)
  R1 native TTS ────▶ speaks the response

Creation (typed):
  R1 browser ────────▶ POST /sessions/{id}/msg
  Warren app.py ─────▶ adapter.send(BackendMessage(kind="user_message",...))
  NanoClaw ──────────▶ runs agent, streams callbacks
  Warren callback ───▶ bus.publish(session_id, {type:"text", content:"..."})
  bus ───────────────▶ SSE queue (Creation sees it)
                     ▶ Voice WS queue (if connected, speaks it)
```

Both paths are symmetric. A voice message shows up in the Creation chat.
A typed message plays through TTS if the voice WS is connected.

## Open Questions

1. **WS path:** The R1 firmware may expect the WebSocket at `/` rather than
   `/ws/voice`. Need to test with a real device and adjust if needed.
2. **TLS:** Traefik handles TLS termination for HTTPS. Need to confirm it also
   handles `wss://` upgrade correctly (it should by default).
3. **Text accumulation:** Should we accumulate text events into one final TTS
   utterance, or stream deltas for real-time speech? Start with accumulating
   (simpler, avoids choppy TTS), optimize later if latency is bad.
