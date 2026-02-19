"""Session lifecycle management -- background sweep task."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from warren.db import Database

logger = logging.getLogger(__name__)


async def sweep_sessions(
    db: Database,
    idle_minutes: int = 10,
    suspend_hours: int = 2,
    cleanup_days: int = 7,
) -> dict:
    """Run one lifecycle sweep. Returns counts of transitions."""
    now = datetime.now(timezone.utc)
    idle_threshold = (now - timedelta(minutes=idle_minutes)).isoformat()
    suspend_threshold = (now - timedelta(hours=suspend_hours)).isoformat()
    cleanup_threshold = (now - timedelta(days=cleanup_days)).isoformat()
    changes = {"idled": 0, "suspended": 0, "terminated": 0}

    sessions = await db.list_sessions()
    for s in sessions:
        if s["status"] == "active" and s["last_active"] < idle_threshold:
            await db.update_status(s["id"], "idle")
            changes["idled"] += 1
        elif s["status"] == "idle" and s["last_active"] < suspend_threshold:
            await db.update_status(s["id"], "suspended")
            changes["suspended"] += 1
        elif s["status"] == "suspended" and s["last_active"] < cleanup_threshold:
            await db.update_status(s["id"], "terminated")
            changes["terminated"] += 1

    return changes


async def lifecycle_loop(db: Database, interval: int = 60, **kwargs) -> None:
    """Run sweep_sessions on a loop. Intended as a background task."""
    while True:
        try:
            changes = await sweep_sessions(db, **kwargs)
            total = sum(changes.values())
            if total:
                logger.info("Lifecycle sweep: %s", changes)
        except Exception:
            logger.exception("Lifecycle sweep failed")
        await asyncio.sleep(interval)
