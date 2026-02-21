"""Direct backend adapter -- runs Claude CLI via subprocess.

Wraps the existing ClaudeRunner, adapting its async-generator interface
to the message/event BackendAdapter protocol.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from warren.adapters import BackendEvent, BackendMessage
from warren.claude_runner import ClaudeRunner

logger = logging.getLogger(__name__)


class DirectAdapter:
    """Backend adapter that runs Claude CLI directly via subprocess."""

    def __init__(self, claude_bin: str = "claude", max_concurrent: int = 4):
        self._runner = ClaudeRunner(
            claude_bin=claude_bin,
            max_concurrent=max_concurrent,
        )
        self._event_queue: asyncio.Queue[BackendEvent] = asyncio.Queue()
        self._tasks: dict[str, asyncio.Task] = {}

    async def start(self) -> None:
        """No-op for direct adapter (no external connections)."""

    async def stop(self) -> None:
        """Cancel all running sessions."""
        for task in self._tasks.values():
            task.cancel()
        self._tasks.clear()

    async def send(self, message: BackendMessage) -> None:
        """Handle an incoming message from Warren."""
        if message.kind in ("new_session", "user_message"):
            self._spawn_run(message)
        elif message.kind == "cancel":
            task = self._tasks.pop(message.session_id, None)
            if task:
                task.cancel()

    async def events(self) -> AsyncIterator[BackendEvent]:
        """Yield events from all running sessions."""
        while True:
            event = await self._event_queue.get()
            yield event

    def _spawn_run(self, message: BackendMessage) -> None:
        """Start a Claude CLI subprocess for a session."""
        session_id = message.session_id
        payload = message.payload

        async def _run() -> None:
            try:
                async for event in self._runner.run(
                    message=payload["message"],
                    repo_path=payload["repo_path"],
                    resume_session_id=payload.get("resume_session_id"),
                    model=payload.get("model", ""),
                    append_system_prompt=payload.get(
                        "append_system_prompt",
                        "",
                    ),
                ):
                    await self._event_queue.put(
                        BackendEvent(
                            kind=event["type"],
                            session_id=session_id,
                            data=event,
                        )
                    )
            except FileNotFoundError as exc:
                path = exc.filename or payload.get("repo_path", "unknown")
                msg = f"Repo not found: {path}"
                await self._event_queue.put(
                    BackendEvent(
                        kind="error",
                        session_id=session_id,
                        data={"type": "error", "message": msg},
                    )
                )
                await self._event_queue.put(
                    BackendEvent(
                        kind="status",
                        session_id=session_id,
                        data={"type": "status", "state": "waiting"},
                    )
                )
            except Exception as exc:
                logger.exception(
                    "Direct adapter: session %s failed",
                    session_id,
                )
                await self._event_queue.put(
                    BackendEvent(
                        kind="error",
                        session_id=session_id,
                        data={"type": "error", "message": str(exc)},
                    )
                )
                await self._event_queue.put(
                    BackendEvent(
                        kind="status",
                        session_id=session_id,
                        data={"type": "status", "state": "waiting"},
                    )
                )
            finally:
                self._tasks.pop(session_id, None)

        self._tasks[session_id] = asyncio.create_task(_run())
