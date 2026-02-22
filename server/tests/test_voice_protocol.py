"""Tests for OpenClaw voice protocol message builders/parsers."""

import json

import pytest

from warren.voice_protocol import (
    build_challenge,
    build_chat_delta,
    build_chat_final,
    build_hello_error,
    build_hello_ok,
    build_tick,
    parse_client_message,
)


def test_build_challenge():
    msg = build_challenge("abc123")
    assert msg["type"] == "connect.challenge"
    assert msg["nonce"] == "abc123"


def test_build_hello_ok():
    msg = build_hello_ok("device-1")
    assert msg["type"] == "hello-ok"
    assert msg["deviceId"] == "device-1"


def test_build_hello_error():
    msg = build_hello_error("bad token")
    assert msg["type"] == "hello-error"
    assert msg["reason"] == "bad token"


def test_build_chat_delta():
    msg = build_chat_delta("partial text")
    assert msg["type"] == "chat"
    assert msg["data"]["state"] == "delta"
    assert msg["data"]["text"] == "partial text"


def test_build_chat_final():
    msg = build_chat_final("full response")
    assert msg["type"] == "chat"
    assert msg["data"]["state"] == "final"
    assert msg["data"]["text"] == "full response"


def test_build_tick():
    msg = build_tick()
    assert msg["type"] == "tick"
    assert "timestamp" in msg


def test_parse_connect_message():
    raw = json.dumps({
        "type": "connect",
        "authToken": "tok123",
        "nonce": "abc",
        "protocol": "1.0",
    })
    parsed = parse_client_message(raw)
    assert parsed["type"] == "connect"
    assert parsed["authToken"] == "tok123"
    assert parsed["nonce"] == "abc"


def test_parse_chat_send():
    raw = json.dumps({
        "type": "chat.send",
        "data": {"message": "hello world"},
    })
    parsed = parse_client_message(raw)
    assert parsed["type"] == "chat.send"
    assert parsed["data"]["message"] == "hello world"


def test_parse_invalid_json():
    with pytest.raises(ValueError, match="Invalid message"):
        parse_client_message("not json {{{")


def test_parse_missing_type():
    with pytest.raises(ValueError, match="Missing 'type'"):
        parse_client_message(json.dumps({"data": "no type"}))
