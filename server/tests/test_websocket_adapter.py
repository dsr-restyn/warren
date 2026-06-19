import asyncio

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

from warren.adapters import BackendMessage
from warren.adapters.websocket import AgentWebSocketAdapter


def test_agent_websocket_adapter_init():
    adapter = AgentWebSocketAdapter(internal_secret="secret", admin_token="admin")
    assert adapter._internal_secret == "secret"
    assert adapter._admin_token == "admin"
    assert len(adapter._active_connections) == 0


def test_send_no_connections():
    adapter = AgentWebSocketAdapter()

    async def run():
        msg = BackendMessage(kind="user_message", session_id="abc", payload={"message": "hello"})
        await adapter.send(msg)

        # Should have generated an error event in queue
        event = await adapter._event_queue.get()
        assert event.kind == "error"
        assert event.session_id == "abc"
        assert "No agent connected" in event.data["content"]

    asyncio.run(run())


def test_websocket_unauthenticated_close():
    from fastapi.websockets import WebSocketDisconnect

    app = FastAPI()
    adapter = AgentWebSocketAdapter(internal_secret="super-secret")

    @app.websocket("/api/agent/ws")
    async def ws_endpoint(websocket: WebSocket):
        await adapter.handle_websocket(websocket)

    client = TestClient(app)

    # Test unauthenticated connection is rejected/closed
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect("/api/agent/ws") as websocket:
            websocket.receive_json()
    assert excinfo.value.code == 4001

def test_websocket_no_secret_configured_fails_closed():
    """With no secret configured the gateway must reject all connections."""
    from fastapi.websockets import WebSocketDisconnect

    app = FastAPI()
    adapter = AgentWebSocketAdapter()  # no internal_secret, no admin_token

    @app.websocket("/api/agent/ws")
    async def ws_endpoint(websocket: WebSocket):
        await adapter.handle_websocket(websocket)

    client = TestClient(app)

    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect("/api/agent/ws?token=anything") as websocket:
            websocket.receive_json()
    assert excinfo.value.code == 4001
    assert len(adapter._active_connections) == 0


def test_websocket_wrong_token_rejected():
    from fastapi.websockets import WebSocketDisconnect

    app = FastAPI()
    adapter = AgentWebSocketAdapter(internal_secret="super-secret")

    @app.websocket("/api/agent/ws")
    async def ws_endpoint(websocket: WebSocket):
        await adapter.handle_websocket(websocket)

    client = TestClient(app)

    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect("/api/agent/ws?token=wrong") as websocket:
            websocket.receive_json()
    assert excinfo.value.code == 4001


def test_websocket_authenticated_integration():
    app = FastAPI()
    adapter = AgentWebSocketAdapter(internal_secret="super-secret")

    @app.websocket("/api/agent/ws")
    async def ws_endpoint(websocket: WebSocket):
        await adapter.handle_websocket(websocket)

    client = TestClient(app)

    # Test authenticated connection with token query param
    with client.websocket_connect("/api/agent/ws?token=super-secret") as websocket:
        assert len(adapter._active_connections) == 1

        # Test sending a backend message (Warren -> Agent)
        msg = BackendMessage(
            kind="user_message", session_id="session123", payload={"message": "hello agent"}
        )

        # Run async send
        asyncio.run(adapter.send(msg))

        # Client receives message
        data = websocket.receive_json()
        assert data["kind"] == "user_message"
        assert data["session_id"] == "session123"
        assert data["payload"]["message"] == "hello agent"

        # Test client sending an event back to Warren (Agent -> Warren)
        event_payload = {
            "kind": "text",
            "session_id": "session123",
            "data": {"type": "text", "content": "hello user"},
        }
        websocket.send_json(event_payload)

        # Adapter receives event
        async def get_event():
            return await adapter._event_queue.get()

        event = asyncio.run(get_event())
        assert event.kind == "text"
        assert event.session_id == "session123"
        assert event.data["content"] == "hello user"
