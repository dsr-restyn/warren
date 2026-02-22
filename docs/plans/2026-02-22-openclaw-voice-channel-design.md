# OpenClaw Voice Channel — Design Document

**Date:** 2026-02-22
**Status:** Draft — pending review
**Branch:** `feat/openclaw-voice`

## Problem

Warren's Rabbit R1 creation supports text chat, but the R1's killer feature — push-to-talk voice — isn't usable. The `webkitSpeechRecognition` API exists in the R1's Android WebView but doesn't work (known Chromium limitation: the speech service never connects to the mic). `MediaRecorder` + Whisper is viable but costs per utterance and doesn't give us native TTS on responses.

## Discovery

The R1 natively supports pairing with an OpenClaw gateway — an open-source, self-hosted AI assistant. When paired:

1. The R1 performs STT internally (via Rabbit's cloud) and sends **text transcripts** over WebSocket
2. The gateway sends text responses back, and the R1 speaks them via **native TTS**
3. No audio processing needed on our end — the R1 handles both STT and TTS

The OpenClaw protocol is open source (TypeScript, MIT license) with well-documented WebSocket RPC.

## Solution

Add an `OpenClawChannel` to NanoClaw that implements a minimal OpenClaw-compatible WebSocket gateway. The R1 pairs with it and sends voice transcripts as regular messages. Responses stream back for native TTS playback.

## Architecture

```
R1 Device (PTT → native STT → text)
    │
    │ wss://openclaw.yourdomain.com
    │ (Traefik/Dokploy TLS termination)
    │
    ▼
┌─────────────────────────────────┐
│  NanoClaw Container             │
│                                 │
│  ┌───────────────────────────┐  │
│  │  OpenClawChannel          │  │
│  │  (WebSocket server :18789)│  │
│  │                           │  │
│  │  • 3-step handshake       │  │
│  │  • Token-based pairing    │  │
│  │  • chat.send → onMessage  │  │
│  │  • chat events ← response │  │
│  └───────────┬───────────────┘  │
│              │                  │
│              │ onMessage()      │
│              ▼                  │
│  ┌───────────────────────────┐  │
│  │  Message Queue / Loop     │  │
│  │  (same as WhatsApp/Warren)│  │
│  └───────────┬───────────────┘  │
│              │                  │
│              ▼                  │
│  ┌───────────────────────────┐  │
│  │  Agent Container (stdin)  │  │
│  └───────────┬───────────────┘  │
│              │ stdout           │
│              ▼                  │
│  channel.sendMessage()          │
│  + notifyBroadcastChannels()    │
└─────────────────────────────────┘
```

## Protocol — Minimal Subset

We implement only the messages needed for voice I/O. Everything else returns `{ ok: false, error: "not_implemented" }`.

### Handshake (3-step)

**Step 1 — Server → Client: `connect.challenge`**
```json
{
  "type": "event",
  "event": "connect.challenge",
  "payload": { "nonce": "<random-hex>", "ts": 1737264000000 }
}
```

**Step 2 — Client → Server: `connect`**
```json
{
  "type": "req",
  "id": "req-001",
  "method": "connect",
  "params": {
    "minProtocol": 3,
    "maxProtocol": 3,
    "client": { "id": "r1", "version": "...", "platform": "android", "mode": "node" },
    "role": "node",
    "caps": ["voice"],
    "auth": { "token": "<pairing-token-or-device-token>" },
    "device": { "id": "<device-fingerprint>" }
  }
}
```

**Step 3 — Server → Client: `hello-ok`**
```json
{
  "type": "res",
  "id": "req-001",
  "ok": true,
  "payload": {
    "type": "hello-ok",
    "protocol": 3,
    "server": { "version": "warren-1.0", "connId": "<uuid>" },
    "methods": ["connect", "chat.send"],
    "events": ["connect.challenge", "chat", "tick"],
    "auth": { "deviceToken": "<jwt>", "role": "node", "scopes": [] },
    "policy": { "maxPayload": 65536, "tickIntervalMs": 15000 }
  }
}
```

### Voice Flow

**Client → Server: `chat.send`**
```json
{
  "type": "req",
  "id": "req-042",
  "method": "chat.send",
  "params": {
    "sessionKey": "agent:default:main",
    "message": "what's the weather like today?"
  }
}
```

**Server → Client: `chat` events (streaming)**
```json
{
  "type": "event",
  "event": "chat",
  "payload": {
    "runId": "<uuid>",
    "sessionKey": "agent:default:main",
    "seq": 0,
    "state": "delta",
    "message": { "text": "Looking up the weather..." }
  }
}
```

**Server → Client: `chat` event (final)**
```json
{
  "type": "event",
  "event": "chat",
  "payload": {
    "runId": "<uuid>",
    "sessionKey": "agent:default:main",
    "seq": 5,
    "state": "final",
    "message": { "text": "It's 72°F and sunny in your area." }
  }
}
```

### Keepalive

**Server → Client: `tick`** (every 15 seconds)
```json
{ "type": "event", "event": "tick", "payload": { "ts": 1737264015000 } }
```

## Pairing System

### Flow

1. User hits `GET /pair/openclaw` on Warren's HTTP server
2. Warren generates a 32-byte random hex pairing token (5 min expiry)
3. Warren stores the token and returns a QR code PNG
4. QR encodes: `{ "type": "clawdbot-gateway", "version": 1, "ips": ["<domain-or-ip>"], "port": 18789, "token": "<pairing-token>", "protocol": "wss" }`
5. User scans QR on R1 (Settings → OpenClaw)
6. R1 connects to the WebSocket with the pairing token in `auth.token`
7. OpenClawChannel validates the token, issues a persistent device token
8. R1 stores the device token, auto-reconnects in future

### Device Store

JSON file at `{DATA_DIR}/openclaw-devices.json`:
```json
{
  "devices": {
    "<device-id>": {
      "deviceToken": "<jwt-or-random>",
      "pairedAt": "2026-02-22T15:00:00Z",
      "lastSeen": "2026-02-22T16:30:00Z",
      "platform": "android",
      "clientId": "r1"
    }
  },
  "pendingTokens": {
    "<pairing-token>": {
      "createdAt": "2026-02-22T15:00:00Z",
      "expiresAt": "2026-02-22T15:05:00Z"
    }
  }
}
```

## Channel Implementation

### Interface Compliance

```typescript
class OpenClawChannel implements Channel {
  name = "openclaw";
  connect(): Promise<void>;        // Start WS server
  disconnect(): Promise<void>;     // Close WS server + connections
  isConnected(): boolean;          // WS server listening?
  ownsJid(jid: string): boolean;   // jid.startsWith("openclaw:")
  sendMessage(jid, text): Promise<void>;   // Stream chat events
  sendProgress(jid, tool, summary): Promise<void>;  // Chat delta
  sendResult(jid, summary): Promise<void>;           // Chat final
}
```

### JID Convention

- Format: `openclaw:{deviceId}`
- Example: `openclaw:a1b2c3d4e5f6`
- Registered in NanoClaw's group system like WhatsApp groups

### Response Streaming

When the agent produces output, `sendMessage()` sends it as `chat` event frames:

- For incremental text: `state: "delta"` with the new chunk
- For final response: `state: "final"` with the complete text
- The R1's native TTS picks up the final text and speaks it

## Docker / Networking

### docker-compose.yml changes

```yaml
nanoclaw:
  ports:
    - "18789:18789"
  environment:
    - OPENCLAW_PORT=${OPENCLAW_PORT:-18789}
    - OPENCLAW_DOMAIN=${OPENCLAW_DOMAIN:-}
```

### Reverse Proxy

Dokploy/Traefik route for `openclaw.yourdomain.com`:
- Protocol: WebSocket (upgrade support required)
- TLS termination at Traefik → `wss://` from R1's perspective
- Backend: `ws://nanoclaw:18789`

## Dependencies

- `ws` — WebSocket server (already in npm ecosystem, battle-tested)
- `qrcode` — QR code PNG generation for pairing endpoint

## Error Handling

| Scenario | Behavior |
|----------|----------|
| R1 disconnects | Mark channel not connected, queue responses |
| R1 reconnects (device token) | Resume, flush queued messages |
| Invalid pairing token | Close connection with auth error frame |
| Expired pairing token | Close connection with auth error frame |
| Agent timeout | Send `chat` error event to R1 |
| Unknown protocol method | Respond `{ ok: false, error: "not_implemented" }` |
| WS server crash | NanoClaw restarts (Docker restart policy) |

## Testing Strategy

- **Unit tests:** Protocol message serialization/deserialization
- **Unit tests:** Pairing token lifecycle (generate, validate, expire)
- **Unit tests:** Channel interface compliance (ownsJid, isConnected, etc.)
- **Integration test:** Mock WS client → handshake → chat.send → receive chat events
- **Manual test:** Actual R1 pairing and voice round-trip

## Files to Create/Modify

### New files
| File | Purpose | ~Lines |
|------|---------|--------|
| `nanoclaw/src/channels/openclaw.ts` | Channel implementation + WS server | 400-500 |
| `nanoclaw/src/channels/openclaw.test.ts` | Unit + integration tests | 300 |
| `nanoclaw/src/channels/openclaw-protocol.ts` | Protocol types + message builders | 150 |

### Modified files
| File | Change |
|------|--------|
| `nanoclaw/src/index.ts` | Wire OpenClawChannel into startup |
| `nanoclaw/package.json` | Add `ws`, `qrcode` dependencies |
| `docker-compose.yml` | Expose port 18789, add env vars |
| `server/src/warren/routes.py` | Add `/pair/openclaw` pairing endpoint |

## Security

- Pairing tokens: 32-byte random hex, 5-minute expiry, single-use
- Device tokens: random hex, no expiry, revocable via device store
- WebSocket over TLS (Traefik termination)
- All unused protocol methods return error (no silent acceptance)
- Single-device pairing by default (extendable to multi-device)

## Future Enhancements (not in v1)

- Multi-device support (pair multiple R1s)
- `node.invoke` for camera access (snap photos from R1)
- Voice wake word (`voicewake.set`) for hands-free activation
- Bi-directional session sync with Warren creation
- mDNS/Tailscale discovery for pure-LAN deployments
