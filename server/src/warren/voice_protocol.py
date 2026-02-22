"""OpenClaw gateway protocol message builders and parsers.

Implements the minimal subset of the OpenClaw WebSocket protocol (v3)
needed for R1 PTT voice input/output. Pure functions, no I/O.

Frame types (per OpenClaw spec):
  req:   {type:"req",   id, method, params?}
  res:   {type:"res",   id, ok, payload?, error?}
  event: {type:"event", event, payload?, seq?}

Protocol flow:
  S->C: event  connect.challenge {nonce, ts}
  C->S: req    connect           {auth:{token}, client:{...}, ...}
  S->C: res    hello-ok          {protocol, policy, auth}
  C->S: req    chat.send         {sessionKey, message, idempotencyKey}
  S->C: event  chat              {sessionKey, state:"delta"|"final", message}
  S->C: event  tick              {ts}
"""

from __future__ import annotations

import json
import time
import uuid

# --- Event builders (server -> client) ---


def build_challenge(nonce: str) -> dict:
    """Build a connect.challenge event sent after WS open."""
    return {
        "type": "event",
        "event": "connect.challenge",
        "payload": {
            "nonce": nonce,
            "ts": int(time.time() * 1000),
        },
    }


def build_hello_ok(request_id: str, device_token: str) -> dict:
    """Build a hello-ok response confirming successful authentication."""
    return {
        "type": "res",
        "id": request_id,
        "ok": True,
        "payload": {
            "type": "hello-ok",
            "protocol": 3,
            "server": {"version": "warren/0.1.0", "connId": uuid.uuid4().hex[:12]},
            "features": {
                "methods": ["chat.send", "chat.history", "chat.abort"],
                "events": ["chat", "tick", "connect.challenge"],
            },
            "snapshot": {},
            "auth": {
                "deviceToken": device_token,
                "role": "node",
                "scopes": [],
            },
            "policy": {
                "maxPayload": 1048576,
                "maxBufferedBytes": 4194304,
                "tickIntervalMs": 15000,
            },
        },
    }


def build_hello_error(request_id: str, reason: str) -> dict:
    """Build an error response for failed authentication."""
    return {
        "type": "res",
        "id": request_id,
        "ok": False,
        "error": {"code": "AUTH_FAILED", "message": reason},
    }


def build_chat_event(
    session_key: str, run_id: str, seq: int, state: str, text: str,
    *, stop_reason: str | None = None,
) -> dict:
    """Build a chat event (delta or final)."""
    payload: dict = {
        "runId": run_id,
        "sessionKey": session_key,
        "seq": seq,
        "state": state,
    }
    if text:
        payload["message"] = {
            "role": "assistant",
            "content": [{"type": "text", "text": text}],
            "timestamp": int(time.time() * 1000),
        }
    if stop_reason:
        payload["stopReason"] = stop_reason
    return {
        "type": "event",
        "event": "chat",
        "payload": payload,
    }


def build_chat_ack(request_id: str, run_id: str, session_key: str) -> dict:
    """Build a response acknowledging a chat.send request."""
    return {
        "type": "res",
        "id": request_id,
        "ok": True,
        "payload": {
            "runId": run_id,
            "sessionKey": session_key,
        },
    }


def build_tick() -> dict:
    """Build a keepalive tick event."""
    return {
        "type": "event",
        "event": "tick",
        "payload": {"ts": int(time.time() * 1000)},
    }


def parse_frame(raw: str) -> dict:
    """Parse a client WebSocket frame. Raises ValueError on bad input."""
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON: {e}") from e
    if "type" not in msg:
        raise ValueError("Missing 'type' field")
    return msg
