"""Agent WebSocket backend adapter.

Exposes a WebSocket-based gateway endpoint for arbitrary personal agents
to connect to Warren. Acts as a general-purpose proxy layer.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import AsyncIterator

from fastapi import WebSocket

from warren.adapters import BackendAdapter, BackendEvent, BackendMessage

logger = logging.getLogger(__name__)


class AgentWebSocketAdapter(BackendAdapter):
    """Backend adapter that acts as a WebSocket server for arbitrary personal agents."""

    def __init__(self, internal_secret: str = "", admin_token: str = ""):
        self._internal_secret = internal_secret
        self._admin_token = admin_token
        self._event_queue: asyncio.Queue[BackendEvent] = asyncio.Queue()
        self._active_connections: set[WebSocket] = set()

    async def start(self) -> None:
        """Start the adapter."""
        logger.info("AgentWebSocketAdapter started. Awaiting agent connections...")

    async def stop(self) -> None:
        """Clean shutdown. Close all active connections."""
        logger.info("AgentWebSocketAdapter stopping. Closing active agent connections...")
        for ws in list(self._active_connections):
            try:
                await ws.close(code=1001, reason="Server shutting down")
            except Exception:
                pass
        self._active_connections.clear()

    async def handle_websocket(self, websocket: WebSocket) -> None:
        """Handle a new incoming agent WebSocket connection."""
        await websocket.accept()

        # Extract token for authentication
        token = websocket.query_params.get("token")
        if not token:
            auth_header = websocket.headers.get("authorization")
            if auth_header and auth_header.lower().startswith("bearer "):
                token = auth_header[7:]

        # Fail closed: the agent gateway must have a secret configured. Without
        # one, any anonymous client could connect and drive sessions.
        if not (self._internal_secret or self._admin_token):
            logger.error(
                "Refusing agent connection: no WARREN_INTERNAL_SECRET (or admin "
                "token) is configured. Set WARREN_INTERNAL_SECRET to enable the "
                "agent WebSocket gateway."
            )
            await websocket.close(code=4001, reason="Server not configured for agent auth")
            return

        # Constant-time comparison against each configured secret.
        is_authenticated = bool(token) and (
            (self._internal_secret and secrets.compare_digest(token, self._internal_secret))
            or (self._admin_token and secrets.compare_digest(token, self._admin_token))
        )

        if not is_authenticated:
            logger.warning("Unauthenticated agent connection attempt from %s", websocket.client)
            await websocket.close(code=4001, reason="Unauthorized")
            return

        self._active_connections.add(websocket)
        logger.info("Agent connected from %s", websocket.client)

        try:
            while True:
                data = await websocket.receive_json()
                logger.debug("Received event from agent: %s", data)

                kind = data.get("kind")
                session_id = data.get("session_id")
                event_data = data.get("data")

                if kind and session_id and isinstance(event_data, dict):
                    # Ensure the data payload contains the type key
                    if "type" not in event_data:
                        event_data["type"] = kind

                    event = BackendEvent(
                        kind=kind,
                        session_id=session_id,
                        data=event_data,
                    )
                    await self._event_queue.put(event)
                else:
                    logger.warning("Invalid event format received from agent: %s", data)
        except Exception as e:
            logger.info("Agent connection lost with %s: %s", websocket.client, e)
        finally:
            self._active_connections.discard(websocket)

    async def send(self, message: BackendMessage) -> None:
        """Send a backend message to connected agents."""
        if not self._active_connections:
            logger.warning("No connected agents to receive message: %s", message)
            if message.session_id:
                err_event = BackendEvent(
                    kind="error",
                    session_id=message.session_id,
                    data={
                        "type": "error",
                        "content": "No agent connected to proxy layer. "
                        "Please start your personal agent.",
                    },
                )
                await self._event_queue.put(err_event)
            return

        payload = {
            "kind": message.kind,
            "session_id": message.session_id,
            "payload": message.payload,
        }

        # Broadcast to all active connections
        for ws in list(self._active_connections):
            try:
                await ws.send_json(payload)
            except Exception as e:
                logger.exception("Failed to send message to agent: %s", e)
                self._active_connections.discard(ws)

    async def events(self) -> AsyncIterator[BackendEvent]:
        """Yield events received from connected agents."""
        while True:
            event = await self._event_queue.get()
            yield event
