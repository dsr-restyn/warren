"""NanoClaw IPC file writer.

Writes JSON message and task files to NanoClaw's IPC directory using
atomic temp-file-then-rename to avoid partial reads.
"""

from __future__ import annotations

import json
import os
import tempfile
import time


def write_ipc_message(
    ipc_dir: str,
    group: str,
    sender: str,
    text: str,
) -> str:
    """Write a message file to NanoClaw's IPC directory."""
    msg_dir = os.path.join(ipc_dir, group, "messages")
    os.makedirs(msg_dir, exist_ok=True)

    payload = {
        "type": "inbound",
        "chatJid": sender,
        "sender": sender,
        "senderName": "Warren User",
        "text": text,
        "timestamp": int(time.time() * 1000),
    }

    filename = f"{int(time.time() * 1000)}.json"
    filepath = os.path.join(msg_dir, filename)

    fd, tmp = tempfile.mkstemp(dir=msg_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.rename(tmp, filepath)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    return filepath


def write_ipc_task(
    ipc_dir: str,
    group: str,
    task_id: str,
    payload: dict,
) -> str:
    """Write a task file to NanoClaw's IPC directory."""
    task_dir = os.path.join(ipc_dir, group, "tasks")
    os.makedirs(task_dir, exist_ok=True)

    filename = f"{task_id}.json"
    filepath = os.path.join(task_dir, filename)

    fd, tmp = tempfile.mkstemp(dir=task_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.rename(tmp, filepath)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    return filepath
