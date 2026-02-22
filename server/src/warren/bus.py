"""Pub/sub event bus for session events.

Multiple consumers (SSE, voice WS) can subscribe to the same session.
Each subscriber gets its own asyncio.Queue. Publishing broadcasts to all.
"""

from __future__ import annotations

import asyncio


class SessionBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[asyncio.Queue]] = {}

    def subscribe(self, session_id: str) -> asyncio.Queue:
        """Create and return a new subscriber queue for a session."""
        q: asyncio.Queue = asyncio.Queue()
        self._subs.setdefault(session_id, []).append(q)
        return q

    def unsubscribe(self, session_id: str, q: asyncio.Queue) -> None:
        """Remove a subscriber queue. Safe to call if already removed."""
        subs = self._subs.get(session_id, [])
        if q in subs:
            subs.remove(q)
        if not subs:
            self._subs.pop(session_id, None)

    async def publish(self, session_id: str, event: dict) -> None:
        """Send an event to all subscribers of a session."""
        for q in self._subs.get(session_id, []):
            await q.put(event)

    def has_subscribers(self, session_id: str) -> bool:
        """Check if any queues are subscribed to a session."""
        return bool(self._subs.get(session_id))

    def remove_session(self, session_id: str) -> None:
        """Remove all subscribers for a session."""
        self._subs.pop(session_id, None)

    def active_sessions(self) -> list[str]:
        """Return list of session IDs with active subscribers."""
        return list(self._subs.keys())
