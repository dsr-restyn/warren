"""Manage Claude Code CLI subprocesses."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator

logger = logging.getLogger(__name__)


def parse_stream_line(line: str) -> dict | None:
    """Parse a single line of claude --output-format stream-json output.

    Returns a structured event dict or None if the line should be skipped.
    """
    try:
        data = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None

    msg_type = data.get("type")

    # Assistant message with content blocks
    if msg_type == "assistant":
        content = data.get("message", {}).get("content", [])
        for block in content:
            if block.get("type") == "text":
                return {"type": "text", "content": block.get("text", "")}
            if block.get("type") == "tool_use":
                return {
                    "type": "tool",
                    "action": block.get("name", "unknown"),
                    "file": block.get("input", {}).get("file_path"),
                    "cmd": block.get("input", {}).get("command"),
                }

    # Result message (final output)
    if msg_type == "result":
        return {
            "type": "result",
            "summary": data.get("result", ""),
            "session_id": data.get("session_id"),
        }

    return None


class ClaudeRunner:
    """Manages Claude Code CLI subprocess invocations."""

    def __init__(self, claude_bin: str = "claude", max_concurrent: int = 4):
        self._claude_bin = claude_bin
        self._max_concurrent = max_concurrent
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._active: dict[str, asyncio.subprocess.Process] = {}

    @property
    def active_count(self) -> int:
        return len(self._active)

    def _build_command(
        self,
        message: str,
        repo_path: str,
        resume_session_id: str | None = None,
        model: str = "",
        append_system_prompt: str = "",
    ) -> list[str]:
        """Build the claude CLI command."""
        cmd = [
            self._claude_bin,
            "-p",
            message,
            "--output-format",
            "stream-json",
            "--verbose",
            "--dangerously-skip-permissions",
        ]
        if resume_session_id is not None:
            cmd.extend(["--resume", resume_session_id])
        if model:
            cmd.extend(["--model", model])
        if append_system_prompt:
            cmd.extend(["--append-system-prompt", append_system_prompt])
        return cmd

    async def run(
        self,
        message: str,
        repo_path: str,
        resume_session_id: str | None = None,
        run_id: str | None = None,
        model: str = "",
        append_system_prompt: str = "",
    ) -> AsyncGenerator[dict, None]:
        """Run a claude command and yield parsed events.

        Uses create_subprocess_exec (not shell) for safe process spawning.
        """
        async with self._semaphore:
            cmd = self._build_command(
                message,
                repo_path,
                resume_session_id,
                model=model,
                append_system_prompt=append_system_prompt,
            )
            logger.info("Spawning claude: %s (cwd=%s)", " ".join(cmd[:4]) + "...", repo_path)

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=repo_path,
            )

            key = run_id or str(id(proc))
            self._active[key] = proc

            try:
                yield {"type": "status", "state": "working"}

                async for raw_line in proc.stdout:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    event = parse_stream_line(line)
                    if event:
                        yield event

                await proc.wait()

                if proc.returncode != 0:
                    stderr = await proc.stderr.read()
                    yield {
                        "type": "error",
                        "message": stderr.decode("utf-8", errors="replace").strip()
                        or f"claude exited with code {proc.returncode}",
                    }

                yield {"type": "status", "state": "waiting"}
            finally:
                self._active.pop(key, None)
                if proc.returncode is None:
                    proc.terminate()
