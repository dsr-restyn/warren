"""Backend adapter interface for Warren.

Warren uses a message-based adapter protocol to communicate with AI backends.
Send BackendMessages in, receive BackendEvents out. The adapter translates
between Warren's vocabulary and whatever the backend speaks.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class BackendMessage:
    """Message sent from Warren to a backend adapter."""

    kind: str  # "new_session", "user_message", "cancel"
    session_id: str | None = None
    payload: dict = field(default_factory=dict)


@dataclass
class BackendEvent:
    """Event emitted by a backend adapter back to Warren."""

    kind: str  # "text", "tool", "result", "status", "error"
    session_id: str
    data: dict = field(default_factory=dict)


@runtime_checkable
class BackendAdapter(Protocol):
    """Protocol that all backend adapters must satisfy."""

    async def send(self, message: BackendMessage) -> None: ...
    def events(self) -> AsyncIterator[BackendEvent]: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
