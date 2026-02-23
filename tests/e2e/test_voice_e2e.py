"""E2E tests for R1 voice PTT interface (OpenClaw WebSocket protocol)."""

import json

import websockets.sync.client as ws_client


def _ws_url(warren_url: str) -> str:
    """Convert http://host:port to ws://host:port/."""
    return warren_url.replace("http://", "ws://") + "/"


class TestVoiceHandshake:
    def test_challenge_on_connect(self, warren_url):
        """Server sends connect.challenge immediately after WebSocket open."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            msg = json.loads(ws.recv(timeout=5))
            assert msg["type"] == "event"
            assert msg["event"] == "connect.challenge"
            assert "nonce" in msg["payload"]

    def test_full_handshake(self, warren_url, device_token):
        """Challenge -> connect -> hello-ok with valid token."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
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
            assert hello["type"] == "res"
            assert hello["ok"] is True
            assert hello["payload"]["type"] == "hello-ok"

    def test_invalid_token_rejected(self, warren_url):
        """Connect with bad token returns hello-error."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            challenge = json.loads(ws.recv(timeout=5))
            nonce = challenge["payload"]["nonce"]

            ws.send(json.dumps({
                "type": "req",
                "id": "connect-1",
                "method": "connect",
                "params": {
                    "minProtocol": 3,
                    "maxProtocol": 3,
                    "auth": {"token": "bad-token"},
                    "client": {"id": "e2e-test", "version": "1.0", "platform": "test"},
                    "role": "node",
                    "device": {"id": "e2e-device", "nonce": nonce},
                },
            }))

            hello = json.loads(ws.recv(timeout=5))
            assert hello["type"] == "res"
            assert hello["ok"] is False


class TestVoiceChatSend:
    def _handshake(self, ws, device_token: str) -> None:
        """Helper: complete handshake."""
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

    def test_chat_send_gets_ack(self, warren_url, device_token):
        """Sending chat.send returns a chat-ack response."""
        with ws_client.connect(_ws_url(warren_url)) as ws:
            self._handshake(ws, device_token)

            ws.send(json.dumps({
                "type": "req",
                "id": "chat-1",
                "method": "chat.send",
                "params": {
                    "sessionKey": "main",
                    "message": "E2E test message",
                    "idempotencyKey": "e2e-idem-1",
                },
            }))

            ack = json.loads(ws.recv(timeout=10))
            assert ack["type"] == "res"
            assert ack["ok"] is True
            assert ack["id"] == "chat-1"
