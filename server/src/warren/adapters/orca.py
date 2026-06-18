"""Orca backend adapter.

Enables Warren to act as an R1 interface for Orca-managed worktrees,
active terminal sessions, and running agents.

Experimental: this adapter drives a single local Orca terminal and is not
multi-session. The WebSocket adapter is the supported default backend; use
Orca only for local, single-terminal experimentation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from collections.abc import AsyncIterator

from warren.adapters import BackendAdapter, BackendEvent, BackendMessage

logger = logging.getLogger(__name__)


class OrcaAdapter(BackendAdapter):
    """Backend adapter that routes prompt commands to live Orca terminals."""

    def __init__(self, orca_bin: str | None = None):
        # Resolve the Orca CLI binary
        self._orca_bin = (
            orca_bin
            or shutil.which("orca")
            or os.path.expanduser("~/.local/bin/orca")
        )
        self._event_queue: asyncio.Queue[BackendEvent] = asyncio.Queue()
        self._active_terminal: str | None = None
        self._terminal_cursor: int = 0
        self._poll_task: asyncio.Task | None = None
        self._session_id: str | None = None

    async def start(self) -> None:
        """Start the adapter."""
        logger.info("OrcaAdapter started. Using Orca CLI: %s", self._orca_bin)

    async def stop(self) -> None:
        """Clean shutdown."""
        if self._poll_task:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass
        logger.info("OrcaAdapter stopped.")

    async def _run_orca(self, *args: str) -> dict:
        """Run an Orca CLI command and parse the JSON result."""
        cmd = [self._orca_bin] + list(args) + ["--json"]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await proc.communicate()
            if proc.returncode != 0:
                logger.warning(
                    "Orca CLI returned non-zero code %d: %s",
                    proc.returncode,
                    stderr.decode(),
                )

            # Parse output
            output = stdout.decode().strip()
            if not output:
                return {"ok": False, "error": {"message": "Empty response from Orca"}}
            return json.loads(output)
        except Exception as e:
            logger.exception("Failed to run Orca command %s", cmd)
            return {"ok": False, "error": {"message": str(e)}}

    async def _get_or_create_terminal(self) -> str | None:
        """Find an active Orca terminal or spawn a new one."""
        # 1. Check if the runtime server is reachable
        status = await self._run_orca("status")
        if not status.get("ok") or not status.get("result", {}).get("runtime", {}).get("reachable"):
            logger.warning("Orca runtime server is not running or reachable.")
            return None

        # 2. Check for existing live terminals
        terminals_res = await self._run_orca("terminal", "list")
        if terminals_res.get("ok"):
            terminals = terminals_res.get("result", [])
            if terminals:
                # Reuse the most recent/first active terminal
                self._active_terminal = terminals[0]["handle"]
                return self._active_terminal

        # 3. Create a fresh terminal in the active workspace if none exist
        logger.info("No active terminals found. Creating one...")
        create_res = await self._run_orca(
            "terminal", "create",
            "--worktree", "active",
            "--title", "R1 Workspace",
        )
        if create_res.get("ok"):
            self._active_terminal = create_res.get("result", {}).get("handle")
            # Reset cursor for new terminal
            self._terminal_cursor = 0
            return self._active_terminal

        return None

    async def _poll_terminal_output(self, terminal_handle: str) -> None:
        """Continuously reads output from the target terminal and streams it back."""
        idle_counter = 0
        try:
            while True:
                read_res = await self._run_orca(
                    "terminal", "read",
                    "--terminal", terminal_handle,
                    "--cursor", str(self._terminal_cursor),
                    "--limit", "100",
                )
                if read_res.get("ok"):
                    res = read_res.get("result", {})
                    lines = res.get("lines", [])
                    new_cursor = res.get("cursor", self._terminal_cursor)
                    exited = res.get("exited", False)

                    if lines:
                        idle_counter = 0
                        text_content = "\n".join(lines) + "\n"
                        self._terminal_cursor = new_cursor

                        # Stream output chunk
                        await self._event_queue.put(
                            BackendEvent(
                                kind="text",
                                session_id=self._session_id,
                                data={"type": "text", "content": text_content},
                            )
                        )
                    else:
                        idle_counter += 1

                    if exited:
                        logger.info("Orca terminal exited.")
                        break
                else:
                    idle_counter += 1

                # If idle for ~5s, set state back to waiting
                if idle_counter >= 25:
                    await self._event_queue.put(
                        BackendEvent(
                            kind="status",
                            session_id=self._session_id,
                            data={"type": "status", "state": "waiting"},
                        )
                    )
                    idle_counter = 25  # Prevent overflow

                await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            pass

    async def send(self, message: BackendMessage) -> None:
        """Route user prompt to the target Orca terminal."""
        if message.kind not in ("new_session", "user_message"):
            return

        self._session_id = message.session_id
        prompt_text = message.payload.get("message", "")

        # 1. Update status to working
        await self._event_queue.put(
            BackendEvent(
                kind="status",
                session_id=self._session_id,
                data={"type": "status", "state": "working"},
            )
        )

        # 2. Get active terminal
        terminal_handle = await self._get_or_create_terminal()
        if not terminal_handle:
            await self._event_queue.put(
                BackendEvent(
                    kind="error",
                    session_id=self._session_id,
                    data={
                        "type": "error",
                        "message": "Orca runtime unavailable. "
                        "Start Orca with 'orca open' or 'orca serve' first.",
                    },
                )
            )
            await self._event_queue.put(
                BackendEvent(
                    kind="status",
                    session_id=self._session_id,
                    data={"type": "status", "state": "error"},
                )
            )
            return

        # 3. Send prompt text
        logger.info("Routing prompt to Orca terminal %s: %s", terminal_handle, prompt_text)
        send_res = await self._run_orca(
            "terminal", "send",
            "--terminal", terminal_handle,
            "--text", prompt_text,
            "--enter",
        )

        if not send_res.get("ok"):
            err_msg = send_res.get("error", {}).get("message", "Failed to send text to Orca")
            await self._event_queue.put(
                BackendEvent(
                    kind="error",
                    session_id=self._session_id,
                    data={"type": "error", "message": err_msg},
                )
            )
            return

        # 4. Spin up polling task
        if self._poll_task:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass

        self._poll_task = asyncio.create_task(
            self._poll_terminal_output(terminal_handle)
        )

    async def events(self) -> AsyncIterator[BackendEvent]:
        """Yield events received from the Orca terminal loop."""
        while True:
            event = await self._event_queue.get()
            yield event
