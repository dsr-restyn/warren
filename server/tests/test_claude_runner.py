"""Tests for Claude CLI subprocess management."""

import json


class TestBuildCommand:
    async def test_new_session(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/agora",
            resume_session_id=None,
        )
        assert "claude" in cmd
        assert "-p" in cmd
        assert "hello" in cmd
        assert "--output-format" in cmd
        assert "stream-json" in cmd
        assert "--resume" not in cmd

    async def test_resume_session(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="continue",
            repo_path="/home/user/agora",
            resume_session_id="abc123",
        )
        assert "--resume" in cmd
        assert "abc123" in cmd

    async def test_model_flag(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/project",
            model="opus",
        )
        assert "--model" in cmd
        idx = cmd.index("--model")
        assert cmd[idx + 1] == "opus"

    async def test_append_system_prompt_flag(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/project",
            append_system_prompt="You are a Python expert.",
        )
        assert "--append-system-prompt" in cmd
        idx = cmd.index("--append-system-prompt")
        assert cmd[idx + 1] == "You are a Python expert."

    async def test_no_flags_when_empty(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        cmd = runner._build_command(
            message="hello",
            repo_path="/home/user/project",
            model="",
            append_system_prompt="",
        )
        assert "--model" not in cmd
        assert "--append-system-prompt" not in cmd


class TestParseStreamLine:
    async def test_text_content(self):
        from warren.claude_runner import parse_stream_line

        line = json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "Hello world"}]},
        })
        event = parse_stream_line(line)
        assert event is not None
        assert event["type"] == "text"

    async def test_tool_use(self):
        from warren.claude_runner import parse_stream_line

        line = json.dumps({
            "type": "assistant",
            "message": {"content": [
                {"type": "tool_use", "name": "Edit", "input": {"file_path": "/app.py"}}
            ]},
        })
        event = parse_stream_line(line)
        assert event is not None
        assert event["type"] == "tool"

    async def test_ignores_unknown(self):
        from warren.claude_runner import parse_stream_line

        event = parse_stream_line('{"type": "system", "data": "init"}')
        assert event is None or event["type"] in ("text", "tool", "status", "result", "error")

    async def test_invalid_json_returns_none(self):
        from warren.claude_runner import parse_stream_line

        event = parse_stream_line("not json at all")
        assert event is None


class TestRunnerActiveCount:
    async def test_starts_at_zero(self):
        from warren.claude_runner import ClaudeRunner

        runner = ClaudeRunner(claude_bin="claude")
        assert runner.active_count == 0
