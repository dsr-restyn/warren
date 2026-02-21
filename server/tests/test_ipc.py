"""Tests for NanoClaw IPC file writing."""

import json
import os


class TestWriteIpcMessage:
    def test_creates_message_file(self, tmp_path):
        from warren.ipc import write_ipc_message

        path = write_ipc_message(
            ipc_dir=str(tmp_path),
            group="warren",
            sender="warren:session-123",
            text="hello world",
        )
        assert os.path.exists(path)
        with open(path) as f:
            data = json.load(f)
        assert data["type"] == "inbound"
        assert data["text"] == "hello world"
        assert data["chatJid"] == "warren:session-123"
        assert data["sender"] == "warren:session-123"
        assert "timestamp" in data

    def test_creates_directory_structure(self, tmp_path):
        from warren.ipc import write_ipc_message

        write_ipc_message(
            ipc_dir=str(tmp_path),
            group="mygroup",
            sender="warren:abc",
            text="test",
        )
        assert os.path.isdir(tmp_path / "mygroup" / "messages")

    def test_atomic_write_no_tmp_files(self, tmp_path):
        from warren.ipc import write_ipc_message

        write_ipc_message(
            ipc_dir=str(tmp_path),
            group="warren",
            sender="warren:x",
            text="test",
        )
        msg_dir = tmp_path / "warren" / "messages"
        files = list(msg_dir.iterdir())
        assert all(f.suffix == ".json" for f in files)


class TestWriteIpcTask:
    def test_creates_task_file(self, tmp_path):
        from warren.ipc import write_ipc_task

        path = write_ipc_task(
            ipc_dir=str(tmp_path),
            group="warren",
            task_id="daily-report",
            payload={
                "type": "schedule_task",
                "task_id": "daily-report",
                "prompt": "generate daily report",
                "schedule": {"cron": "0 9 * * *"},
                "owner_group": "warren",
            },
        )
        assert os.path.exists(path)
        with open(path) as f:
            data = json.load(f)
        assert data["type"] == "schedule_task"
        assert data["task_id"] == "daily-report"

    def test_creates_tasks_directory(self, tmp_path):
        from warren.ipc import write_ipc_task

        write_ipc_task(
            ipc_dir=str(tmp_path),
            group="warren",
            task_id="test",
            payload={"type": "cancel_task", "task_id": "test", "owner_group": "warren"},
        )
        assert os.path.isdir(tmp_path / "warren" / "tasks")
