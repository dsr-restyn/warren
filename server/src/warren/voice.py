"""Voice WebSocket handler -- OpenClaw protocol for R1 PTT.

Handles the OpenClaw gateway protocol handshake, routes chat.send
requests to the active session via the adapter, and streams responses
back as chat events for TTS.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import uuid

from fastapi import WebSocket, WebSocketDisconnect

from warren.adapters import BackendMessage
from warren.bus import SessionBus
from warren.db import Database
from warren.voice_protocol import (
    build_challenge,
    build_chat_event,
    build_hello_error,
    build_hello_ok,
    build_tick,
    parse_frame,
)

logger = logging.getLogger(__name__)

TICK_INTERVAL = 15


async def voice_handler(
    ws: WebSocket,
    bus: SessionBus,
    db: Database,
    adapter,
    config,
    voice_enabled: bool,
) -> None:
    """Main voice WebSocket handler."""
    if not voice_enabled:
        await ws.close(code=4003, reason="Voice disabled")
        return

    await ws.accept()

    # Check for token in query params (some clients send it in the URL)
    query_token = ws.query_params.get("token", "")
    if query_token:
        logger.warning("Voice: token found in query params")

    # --- Handshake ---
    nonce = secrets.token_hex(16)
    challenge = json.dumps(build_challenge(nonce))
    await ws.send_text(challenge)

    try:
        data = await asyncio.wait_for(ws.receive(), timeout=10.0)
    except asyncio.TimeoutError:
        logger.warning("Voice handshake: timeout waiting for connect")
        return

    if data.get("type") == "websocket.disconnect":
        code = data.get("code", "?")
        logger.warning("Voice handshake: client disconnected with code %s", code)
        return

    raw = data.get("text") or ""
    if not raw and data.get("bytes"):
        raw = data["bytes"].decode("utf-8", errors="replace")

    if not raw:
        logger.warning("Voice handshake: empty message received")
        return

    logger.warning("Voice connect msg: %s", raw[:500])

    try:
        msg = parse_frame(raw)
    except ValueError:
        logger.warning("Voice handshake: invalid frame: %s", raw[:200])
        await ws.close()
        return

    # Expect: {"type": "req", "id": "...", "method": "connect", "params": {...}}
    if msg.get("type") != "req" or msg.get("method") != "connect":
        logger.warning(
            "Voice handshake: expected req/connect, got %s/%s",
            msg.get("type"), msg.get("method"),
        )
        await ws.close()
        return

    request_id = msg.get("id", "")
    params = msg.get("params", {})
    auth = params.get("auth", {})
    token = auth.get("token", "") or auth.get("deviceToken", "")

    # Fall back to query param token if not in connect message
    if not token and query_token:
        token = query_token
        logger.warning("Voice: using query param token")

    if not await db.validate_device_token(token):
        tok_preview = token[:8] if token else "(empty)"
        logger.warning("Voice handshake: invalid token: %s", tok_preview)
        await ws.send_text(json.dumps(build_hello_error(request_id, "invalid token")))
        await ws.close()
        return

    device_id = token[:8]
    await ws.send_text(json.dumps(build_hello_ok(request_id, token)))
    logger.info("Voice client authenticated: %s", device_id)

    # --- Session state ---
    active_session_id: str | None = None
    event_queue: asyncio.Queue | None = None
    run_id = uuid.uuid4().hex[:12]
    chat_seq = 0

    async def find_or_create_session() -> str:
        """Find the most recent active session or create one."""
        nonlocal active_session_id, event_queue

        if active_session_id:
            session = await db.get_session(active_session_id)
            if session and session.get("status") != "terminated":
                return active_session_id

        sessions = await db.list_sessions()
        if sessions:
            sid = sessions[0]["id"]
        else:
            sid = uuid.uuid4().hex
            repo_name = next(iter(config.repos), "")
            await db.create_session(sid, "voice session", repo_name)

        if event_queue and active_session_id:
            bus.unsubscribe(active_session_id, event_queue)
        event_queue = bus.subscribe(sid)
        active_session_id = sid
        return sid

    async def handle_chat_send(msg: dict) -> None:
        """Route a voice message to the active session."""
        nonlocal run_id, chat_seq
        params = msg.get("params", {})
        message = params.get("message", "")
        if not message:
            logger.warning("Voice chat.send: empty message")
            return

        logger.warning("Voice chat.send: %s", message[:100])

        run_id = uuid.uuid4().hex[:12]
        chat_seq = 0

        session_id = await find_or_create_session()
        session = await db.get_session(session_id)

        repo_path = ""
        model = ""
        append_system_prompt = ""
        repo_name = session.get("repo", "") if session else ""

        if repo_name and repo_name in config.repos:
            repo_config = config.repos[repo_name]
            repo_path = repo_config.path
            model = repo_config.model
            append_system_prompt = repo_config.append_system_prompt

        await db.touch(session_id)
        await db.save_message(session_id, message)
        await db.update_status(session_id, "active")

        claude_sid = session.get("claude_session_id") if session else None

        await adapter.send(
            BackendMessage(
                kind="user_message" if claude_sid else "new_session",
                session_id=session_id,
                payload={
                    "message": message,
                    "repo_path": repo_path,
                    "resume_session_id": claude_sid,
                    "model": model,
                    "append_system_prompt": append_system_prompt,
                },
            )
        )

    async def tick_loop():
        """Send keepalive ticks."""
        try:
            while True:
                await asyncio.sleep(TICK_INTERVAL)
                await ws.send_text(json.dumps(build_tick()))
        except (WebSocketDisconnect, Exception):
            pass

    async def event_relay():
        """Relay session events to voice client as chat events."""
        nonlocal event_queue, chat_seq
        accumulated_text = ""
        try:
            while True:
                if not event_queue:
                    await asyncio.sleep(0.1)
                    continue
                try:
                    event = await asyncio.wait_for(event_queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                session_key = active_session_id or ""
                event_type = event.get("type")
                logger.warning("Voice relay got event: %s", event_type)
                if event_type == "text":
                    content = event.get("content", "")
                    if content:
                        accumulated_text += content
                        chat_seq += 1
                        chat_msg = build_chat_event(
                            session_key, run_id, chat_seq, "delta", content,
                        )
                        await ws.send_text(json.dumps(chat_msg))
                elif event_type == "result":
                    summary = event.get("summary", "") or accumulated_text
                    chat_seq += 1
                    chat_msg = build_chat_event(
                        session_key, run_id, chat_seq, "final", summary,
                    )
                    logger.warning("Voice relay sending final: %s", summary[:100])
                    await ws.send_text(json.dumps(chat_msg))
                    accumulated_text = ""
        except WebSocketDisconnect:
            logger.warning("Voice relay: WS disconnected")
        except Exception as e:
            logger.warning("Voice relay error: %s", e)

    # --- Main loop ---
    tick_task = asyncio.create_task(tick_loop())
    relay_task = asyncio.create_task(event_relay())

    try:
        while True:
            raw = await ws.receive_text()
            logger.warning("Voice recv: %s", raw[:300])
            try:
                msg = parse_frame(raw)
            except ValueError:
                continue

            method = msg.get("method", "")
            if msg.get("type") == "req" and method == "chat.send":
                await handle_chat_send(msg)
            elif msg.get("type") == "req":
                logger.warning("Voice: unhandled method: %s", method)
    except WebSocketDisconnect:
        logger.warning("Voice client disconnected: %s", device_id)
    finally:
        tick_task.cancel()
        relay_task.cancel()
        if event_queue and active_session_id:
            bus.unsubscribe(active_session_id, event_queue)
