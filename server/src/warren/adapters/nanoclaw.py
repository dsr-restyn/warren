"""NanoClaw backend adapter -- file-based IPC with NanoClaw.

Warren writes IPC files to NanoClaw's message/task directories.
NanoClaw processes them and sends responses via HTTP callback to
Warren's /internal/nanoclaw/callback endpoint.

See: https://github.com/dsr-restyn/nanoclaw
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator

from warren.adapters import BackendEvent, BackendMessage
from warren.ipc import write_ipc_message, write_ipc_task

logger = logging.getLogger(__name__)


class NanoClawAdapter:
    """Backend adapter that communicates with NanoClaw via file-based IPC."""

    def __init__(self, ipc_dir: str, db_path: str = ""):
        self._ipc_dir = ipc_dir
        self._db_path = db_path
        self._event_queue: asyncio.Queue[BackendEvent] = asyncio.Queue()

    async def start(self) -> None:
        """Verify IPC directories exist."""
        os.makedirs(os.path.join(self._ipc_dir, "warren", "messages"), exist_ok=True)
        os.makedirs(os.path.join(self._ipc_dir, "warren", "tasks"), exist_ok=True)
        logger.info("NanoClawAdapter started, IPC dir: %s", self._ipc_dir)

    async def stop(self) -> None:
        """Clean shutdown."""
        logger.info("NanoClawAdapter stopped")

    async def send(self, message: BackendMessage) -> None:
        """Write an IPC file for NanoClaw to process."""
        if message.kind in ("new_session", "user_message"):
            write_ipc_message(
                ipc_dir=self._ipc_dir,
                group="warren",
                sender=f"warren:{message.session_id}",
                text=message.payload.get("message", ""),
            )
        elif message.kind == "cancel":
            write_ipc_task(
                ipc_dir=self._ipc_dir,
                group="warren",
                task_id=f"cancel-{message.session_id}",
                payload={
                    "type": "cancel_task",
                    "task_id": f"warren-{message.session_id}",
                    "owner_group": "warren",
                },
            )

    async def events(self) -> AsyncIterator[BackendEvent]:
        """Yield events pushed via HTTP callback."""
        while True:
            event = await self._event_queue.get()
            yield event

    async def push_callback(self, session_id: str, text: str) -> None:
        """Called by the /internal/nanoclaw/callback endpoint."""
        await self._event_queue.put(
            BackendEvent(
                kind="text",
                session_id=session_id,
                data={"type": "text", "content": text},
            )
        )
