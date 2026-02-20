"""NanoClaw backend adapter -- file-based IPC with NanoClaw.

Stub implementation. Full IPC integration requires studying NanoClaw's
src/ipc.ts protocol and implementing file-based message passing.

See: https://github.com/qwibitai/nanoclaw
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from warren.adapters import BackendEvent, BackendMessage


class NanoClawAdapter:
    """Backend adapter that communicates with NanoClaw via file-based IPC."""

    def __init__(self, ipc_dir: str):
        self._ipc_dir = ipc_dir

    async def start(self) -> None:
        raise NotImplementedError("NanoClaw adapter not yet implemented")

    async def stop(self) -> None:
        raise NotImplementedError("NanoClaw adapter not yet implemented")

    async def send(self, message: BackendMessage) -> None:
        raise NotImplementedError("NanoClaw adapter not yet implemented")

    async def events(self) -> AsyncIterator[BackendEvent]:
        raise NotImplementedError("NanoClaw adapter not yet implemented")
        yield  # pragma: no cover
