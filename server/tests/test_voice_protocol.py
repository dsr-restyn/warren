"""Tests for OpenClaw gateway protocol message builders/parsers."""

import json

import pytest

from warren.voice_protocol import (
    build_challenge,
    build_chat_event,
    build_hello_error,
    build_hello_ok,
    build_tick,
    parse_frame,
)


def test_build_challenge():
    msg = build_challenge("abc123")
    assert msg["type"] == "event"
    assert msg["event"] == "connect.challenge"
    assert msg["payload"]["nonce"] == "abc123"
    assert "ts" in msg["payload"]


def test_build_hello_ok():
    msg = build_hello_ok("req-1", "tok123")
    assert msg["type"] == "res"
    assert msg["id"] == "req-1"
    assert msg["ok"] is True
    assert msg["payload"]["type"] == "hello-ok"
    assert msg["payload"]["protocol"] == 3
    assert msg["payload"]["auth"]["deviceToken"] == "tok123"
    assert "policy" in msg["payload"]


def test_build_hello_error():
    msg = build_hello_error("req-1", "bad token")
    assert msg["type"] == "res"
    assert msg["id"] == "req-1"
    assert msg["ok"] is False
    assert msg["error"]["message"] == "bad token"


def test_build_chat_delta():
    msg = build_chat_event("sess-1", "run-1", 1, "delta", "partial text")
    assert msg["type"] == "event"
    assert msg["event"] == "chat"
    assert msg["payload"]["state"] == "delta"
    assert msg["payload"]["message"]["role"] == "assistant"
    assert msg["payload"]["message"]["content"] == [{"type": "text", "text": "partial text"}]
    assert "timestamp" in msg["payload"]["message"]
    assert msg["payload"]["sessionKey"] == "sess-1"
    assert msg["payload"]["runId"] == "run-1"
    assert msg["payload"]["seq"] == 1
    assert "stopReason" not in msg["payload"]


def test_build_chat_final():
    msg = build_chat_event("sess-1", "run-1", 2, "final", "full response", stop_reason="end_turn")
    assert msg["type"] == "event"
    assert msg["event"] == "chat"
    assert msg["payload"]["state"] == "final"
    assert msg["payload"]["message"]["content"] == [{"type": "text", "text": "full response"}]
    assert msg["payload"]["stopReason"] == "end_turn"


def test_build_tick():
    msg = build_tick()
    assert msg["type"] == "event"
    assert msg["event"] == "tick"
    assert "ts" in msg["payload"]


def test_parse_connect_request():
    raw = json.dumps({
        "type": "req",
        "id": "1",
        "method": "connect",
        "params": {
            "auth": {"token": "tok123"},
            "client": {"id": "r1", "version": "1.0", "platform": "rabbit"},
        },
    })
    parsed = parse_frame(raw)
    assert parsed["type"] == "req"
    assert parsed["method"] == "connect"
    assert parsed["params"]["auth"]["token"] == "tok123"


def test_parse_chat_send():
    raw = json.dumps({
        "type": "req",
        "id": "2",
        "method": "chat.send",
        "params": {
            "sessionKey": "sess-1",
            "message": "hello world",
            "idempotencyKey": "abc",
        },
    })
    parsed = parse_frame(raw)
    assert parsed["type"] == "req"
    assert parsed["method"] == "chat.send"
    assert parsed["params"]["message"] == "hello world"


def test_parse_invalid_json():
    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_frame("not json {{{")


def test_parse_missing_type():
    with pytest.raises(ValueError, match="Missing 'type'"):
        parse_frame(json.dumps({"data": "no type"}))
