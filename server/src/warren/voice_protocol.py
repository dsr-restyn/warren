"""OpenClaw voice protocol message builders and parsers.

Implements the minimal subset of the OpenClaw WebSocket protocol needed
for R1 PTT voice input/output. Pure functions, no I/O.

Protocol flow:
  S->C: connect.challenge {nonce}
  C->S: connect {authToken, nonce, protocol}
  S->C: hello-ok {deviceId} | hello-error {reason}
  C->S: chat.send {data: {message}}
  S->C: chat {data: {state: "delta"|"final", text}}
  S->C: tick {timestamp}
"""

from __future__ import annotations

import json
import time


def build_challenge(nonce: str) -> dict:
    """Build a connect.challenge message sent to client after WS open."""
    return {"type": "connect.challenge", "nonce": nonce}


def build_hello_ok(device_id: str) -> dict:
    """Build a hello-ok message confirming successful authentication."""
    return {"type": "hello-ok", "deviceId": device_id}


def build_hello_error(reason: str) -> dict:
    """Build a hello-error message for failed authentication."""
    return {"type": "hello-error", "reason": reason}


def build_chat_delta(text: str) -> dict:
    """Build a streaming chat delta (partial response)."""
    return {"type": "chat", "data": {"state": "delta", "text": text}}


def build_chat_final(text: str) -> dict:
    """Build a final chat message (complete response)."""
    return {"type": "chat", "data": {"state": "final", "text": text}}


def build_tick() -> dict:
    """Build a keepalive tick with current timestamp in milliseconds."""
    return {"type": "tick", "timestamp": int(time.time() * 1000)}


def parse_client_message(raw: str) -> dict:
    """Parse a client WebSocket message. Raises ValueError on bad input."""
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid message: {e}") from e
    if "type" not in msg:
        raise ValueError("Missing 'type' field in message")
    return msg
