"""E2E test for full NanoClaw pipeline: voice -> agent -> callback -> response."""

import json
import time

import httpx
import websockets.sync.client as ws_client


def _ws_url(warren_url: str) -> str:
    return warren_url.replace("http://", "ws://") + "/"


def _handshake(ws, device_token: str) -> None:
    """Complete OpenClaw handshake."""
    challenge = json.loads(ws.recv(timeout=5))
    nonce = challenge["payload"]["nonce"]
    ws.send(json.dumps({
        "type": "req",
        "id": "connect-1",
        "method": "connect",
        "params": {
            "minProtocol": 3,
            "maxProtocol": 3,
            "auth": {"token": device_token},
            "client": {"id": "e2e-test", "version": "1.0", "platform": "test"},
            "role": "node",
            "device": {"id": "e2e-device", "nonce": nonce},
        },
    }))
    hello = json.loads(ws.recv(timeout=5))
    assert hello["ok"] is True


class TestFullPipeline:
    def test_voice_message_round_trip(self, warren_url, device_token, auth_headers):
        """Voice chat.send -> NanoClaw processes -> response arrives via WebSocket."""
        with ws_client.connect(_ws_url(warren_url), close_timeout=5) as ws:
            _handshake(ws, device_token)

            ws.send(json.dumps({
                "type": "req",
                "id": "chat-1",
                "method": "chat.send",
                "params": {
                    "sessionKey": "main",
                    "message": "Full pipeline test",
                    "idempotencyKey": "pipeline-1",
                },
            }))

            events = []
            deadline = time.time() + 120
            got_final = False

            while time.time() < deadline and not got_final:
                try:
                    raw = ws.recv(timeout=10)
                    msg = json.loads(raw)
                    events.append(msg)

                    if (
                        msg.get("type") == "event"
                        and msg.get("event") == "chat"
                        and msg.get("payload", {}).get("state") == "final"
                    ):
                        got_final = True
                except TimeoutError:
                    continue

            acks = [e for e in events if e.get("type") == "res" and e.get("id") == "chat-1"]
            assert len(acks) == 1, f"Expected 1 ack, got {len(acks)}: {acks}"

            chat_events = [e for e in events if e.get("event") == "chat"]
            assert len(chat_events) >= 1, f"Expected chat events, got: {events}"

            if got_final:
                final = [e for e in chat_events if e["payload"].get("state") == "final"]
                assert len(final) == 1
                # Final event may or may not have message content
                if "message" in final[0]["payload"]:
                    assert isinstance(final[0]["payload"]["message"], dict)

    def test_voice_message_visible_in_session_list(
        self, warren_url, device_token, auth_headers,
    ):
        """After voice chat.send, session appears in HTTP session list."""
        with ws_client.connect(_ws_url(warren_url), close_timeout=5) as ws:
            _handshake(ws, device_token)

            ws.send(json.dumps({
                "type": "req",
                "id": "chat-1",
                "method": "chat.send",
                "params": {
                    "sessionKey": "main",
                    "message": "Session visibility test",
                    "idempotencyKey": "visibility-1",
                },
            }))

            time.sleep(2)

        resp = httpx.get(f"{warren_url}/sessions", headers=auth_headers)
        assert resp.status_code == 200
        sessions = resp.json()
        assert len(sessions) >= 1
