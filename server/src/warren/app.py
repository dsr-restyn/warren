"""FastAPI app, endpoints, SSE, auth middleware."""

import asyncio
import json
import logging
import secrets
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, Response, WebSocket
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from warren.adapters import BackendMessage
from warren.auth import (
    confirm_pairing,
    generate_creation_qr_png,
    generate_pairing_token,
    generate_qr_png,
    generate_voice_qr_png,
)
from warren.bus import SessionBus
from warren.config import CommandsConfig, Settings, load_config, save_commands, save_repos
from warren.db import Database
from warren.lifecycle import lifecycle_loop
from warren.voice import voice_handler

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)


# -- Request models --


class ConfirmPairingRequest(BaseModel):
    pairing_token: str
    device_name: str


class CreateSessionRequest(BaseModel):
    repo: str = ""
    message: str
    name: str | None = None


class SendMessageRequest(BaseModel):
    message: str


def _nanoclaw_paths(settings: Settings, config) -> tuple[str, str]:
    """Resolve NanoClaw DB path and IPC dir from env vars or config.yaml."""
    backend_cfg = config.backend_config.get("nanoclaw", {})
    data_dir = str(Path(settings.db).parent)
    db_path = (
        settings.nanoclaw_db
        or backend_cfg.get("db_path", "")
        or f"{data_dir}/nanoclaw/store/messages.db"
    )
    ipc_dir = (
        settings.nanoclaw_ipc_dir or backend_cfg.get("ipc_dir", "") or f"{data_dir}/nanoclaw/ipc"
    )
    return db_path, ipc_dir


def create_adapter(settings: Settings, config):
    """Create the configured backend adapter (nanoclaw or websocket or orca)."""
    if settings.backend == "nanoclaw":
        from warren.adapters.nanoclaw import NanoClawAdapter

        db_path, ipc_dir = _nanoclaw_paths(settings, config)
        return NanoClawAdapter(ipc_dir=ipc_dir, db_path=db_path)
    elif settings.backend == "orca":
        from warren.adapters.orca import OrcaAdapter

        return OrcaAdapter()
    else:
        from warren.adapters.websocket import AgentWebSocketAdapter

        return AgentWebSocketAdapter(
            internal_secret=settings.internal_secret,
            admin_token=settings.admin_token,
        )


async def event_pump(adapter, bus: SessionBus, db):
    """Route backend events to per-session SSE queues."""
    async for event in adapter.events():
        await bus.publish(event.session_id, event.data)
        if event.kind == "result" and event.data.get("session_id"):
            await db.update_claude_session_id(event.session_id, event.data["session_id"])

        # Save assistant messages to database
        event_type = event.data.get("type")
        if event_type in ["text", "result", "tool"]:
            content = ""
            if event_type == "text":
                content = event.data.get("content", "")
            elif event_type == "result":
                content = event.data.get("summary", "")
            elif event_type == "tool":
                tool = event.data.get("tool", "")
                detail = event.data.get("summary", "")
                content = f"{tool} {detail}".strip()

            if content:
                await db.save_message(
                    event.session_id,
                    content,
                    role="assistant",
                    event_type=event_type,
                    event_data=json.dumps(event.data),
                )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory."""
    if settings is None:
        settings = Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.db)
        await db.initialize()
        app.state.db = db

        config = load_config(settings.config)
        app.state.config = config
        app.state.settings = settings

        if settings.backend == "nanoclaw":
            import os

            has_api_key = os.environ.get("ANTHROPIC_API_KEY")
            has_oauth = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
            if not has_api_key and not has_oauth:
                logger.warning(
                    "Neither ANTHROPIC_API_KEY nor CLAUDE_CODE_OAUTH_TOKEN set — "
                    "Claude Code sessions will fail. Set one of these environment variables."
                )

        adapter = create_adapter(settings, config)
        await adapter.start()
        app.state.adapter = adapter

        app.state.bus = SessionBus()

        pump_task = asyncio.create_task(
            event_pump(
                adapter,
                app.state.bus,
                db,
            )
        )

        # Start lifecycle sweep background task
        lifecycle_task = asyncio.create_task(
            lifecycle_loop(
                db,
                idle_minutes=config.idle_timeout_minutes,
                suspend_hours=config.suspend_timeout_hours,
                cleanup_days=config.cleanup_days,
            )
        )

        yield

        pump_task.cancel()
        lifecycle_task.cancel()
        await adapter.stop()

        await db.close()

    app = FastAPI(title="Warren", version="0.1.0", lifespan=lifespan)

    # -- Dependencies --

    async def get_db(request: Request) -> Database:
        return request.app.state.db

    async def require_auth(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
    ) -> str:
        # Accept Bearer header or ?token= query param (for EventSource)
        token = None
        if credentials:
            token = credentials.credentials
        else:
            token = request.query_params.get("token")
        if not token:
            raise HTTPException(status_code=401, detail="Missing authorization")
        db: Database = request.app.state.db
        if not await db.validate_device_token(token):
            raise HTTPException(status_code=401, detail="Invalid token")
        return token

    # -- Health --

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    # -- Pairing (admin-gated) --

    async def require_admin(request: Request):
        admin_token = request.app.state.settings.admin_token
        if not admin_token:
            raise HTTPException(
                status_code=503,
                detail="Pairing not configured (set WARREN_ADMIN_TOKEN)",
            )
        provided = request.headers.get("x-admin-token", "")
        if not provided:
            provided = request.cookies.get("warren_admin", "")
        if not provided or not secrets.compare_digest(provided, admin_token):
            raise HTTPException(status_code=403, detail="Invalid admin token")

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_page():
        return HTMLResponse(
            content="""<!DOCTYPE html>
<html>
<head><title>Warren Admin</title>
<style>
body { background: #000; color: #0f0; font-family: monospace; display: flex;
       justify-content: center; align-items: center; height: 100vh; margin: 0; }
form { display: flex; flex-direction: column; gap: 1rem; }
input { background: #111; color: #0f0; border: 1px solid #0f0; padding: .5rem;
        font-family: monospace; font-size: 1rem; }
button { background: #0f0; color: #000; border: none; padding: .5rem 1rem;
         font-family: monospace; font-size: 1rem; cursor: pointer; }
</style></head>
<body><form method="POST" action="/admin/login">
<label>ADMIN TOKEN</label>
<input type="password" name="token" required>
<button type="submit">LOGIN</button>
</form></body></html>"""
        )

    @app.post("/admin/login")
    async def admin_login(request: Request, token: str = Form(...)):
        admin_token = request.app.state.settings.admin_token
        if not admin_token or not secrets.compare_digest(token, admin_token):
            raise HTTPException(status_code=403, detail="Invalid admin token")
        response = RedirectResponse(url="/pair/qr", status_code=303)
        response.set_cookie(
            key="warren_admin",
            value=token,
            httponly=True,
            secure=True,
            samesite="strict",
            max_age=86400,
        )
        return response

    @app.get("/settings", dependencies=[Depends(require_admin)])
    async def settings_page():
        settings_candidates = [
            Path("/app/server/settings.html"),
            Path(__file__).parent.parent.parent / "settings.html",
        ]
        for candidate in settings_candidates:
            if candidate.is_file():
                return HTMLResponse(content=candidate.read_text())
        raise HTTPException(status_code=404, detail="Settings page not found")

    @app.get("/pair", dependencies=[Depends(require_admin)])
    async def pair(db: Database = Depends(get_db)):
        token = await generate_pairing_token(db)
        return {"pairing_token": token}

    @app.get("/pair/qr", dependencies=[Depends(require_admin)])
    async def pair_qr(request: Request, db: Database = Depends(get_db)):
        token = await generate_pairing_token(db)
        server_url = str(request.base_url).rstrip("/")
        png = generate_qr_png(server_url, token)
        return Response(content=png, media_type="image/png")

    @app.get("/install/qr", dependencies=[Depends(require_admin)])
    async def install_qr(request: Request, db: Database = Depends(get_db)):
        server_url = str(request.base_url).rstrip("/")
        # Create a permanent device token — no pairing exchange needed.
        # R1 WebView clears localStorage between launches, so the token
        # lives in the URL and works every time.
        device_token = secrets.token_hex(32)
        await db.store_device_token(device_token, "Rabbit R1")
        png = generate_creation_qr_png(server_url, device_token)
        return Response(content=png, media_type="image/png")

    @app.get("/pair/voice/qr", dependencies=[Depends(require_admin)])
    async def pair_voice_qr(request: Request, db: Database = Depends(get_db)):
        """Generate QR code for R1 voice gateway pairing."""
        if not settings.voice_enabled:
            raise HTTPException(status_code=400, detail="Voice not enabled")
        device_token = secrets.token_hex(32)
        await db.store_device_token(device_token, "R1 Voice")
        server_host = request.base_url.hostname
        png = generate_voice_qr_png(server_host, settings.voice_port, device_token)
        return Response(content=png, media_type="image/png")

    @app.post("/pair/confirm")
    async def pair_confirm(body: ConfirmPairingRequest, db: Database = Depends(get_db)):
        result = await confirm_pairing(db, body.pairing_token, body.device_name)
        if result is None:
            raise HTTPException(status_code=401, detail="Invalid or expired pairing token")
        return result

    # -- Repos --

    @app.get("/repos")
    async def list_repos(request: Request, _token: str = Depends(require_auth)):
        config = request.app.state.config
        return {name: {"path": repo.path} for name, repo in config.repos.items()}

    # -- Commands --

    @app.get("/commands")
    async def list_commands(request: Request, _token: str = Depends(require_auth)):
        config = request.app.state.config
        return {
            "actions": [{"label": a.label, "prompt": a.prompt} for a in config.commands.actions],
            "templates": [
                {"label": t.label, "prompt": t.prompt} for t in config.commands.templates
            ],
            "workflows": [
                {
                    "name": name,
                    "label": wf.label,
                    "steps": wf.steps,
                    "input": wf.input,
                }
                for name, wf in config.workflows.items()
            ],
        }

    @app.put("/config/commands", dependencies=[Depends(require_admin)])
    async def update_commands(body: CommandsConfig, request: Request):
        config_path = request.app.state.settings.config
        save_commands(config_path, body)
        request.app.state.config.commands = body
        return {
            "actions": [{"label": a.label, "prompt": a.prompt} for a in body.actions],
            "templates": [{"label": t.label, "prompt": t.prompt} for t in body.templates],
        }

    @app.get("/config", dependencies=[Depends(require_admin)])
    async def get_config(request: Request):
        config = request.app.state.config
        return {
            "commands": {
                "actions": [
                    {"label": a.label, "prompt": a.prompt} for a in config.commands.actions
                ],
                "templates": [
                    {"label": t.label, "prompt": t.prompt} for t in config.commands.templates
                ],
            },
            "repos": {
                name: {
                    "model": repo.model,
                    "append_system_prompt": repo.append_system_prompt,
                }
                for name, repo in config.repos.items()
            },
        }

    @app.put("/config/repos", dependencies=[Depends(require_admin)])
    async def update_repos(request: Request):
        body = await request.json()
        config_path = request.app.state.settings.config
        save_repos(config_path, body)
        # Update in-memory config
        for name, updates in body.items():
            if name in request.app.state.config.repos:
                repo = request.app.state.config.repos[name]
                repo.model = updates.get("model", "")
                repo.append_system_prompt = updates.get("append_system_prompt", "")
        return {
            name: {
                "model": repo.model,
                "append_system_prompt": repo.append_system_prompt,
            }
            for name, repo in request.app.state.config.repos.items()
            if name in body
        }

    # -- History --

    @app.get("/history")
    async def list_history(
        limit: int = Query(default=20, ge=1, le=100),
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        messages = await db.list_recent_messages(limit=limit)
        return messages

    # -- Sessions --

    @app.get("/sessions/{session_id}/messages")
    async def get_session_messages(
        session_id: str,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        messages = await db.get_session_messages(session_id)

        # Convert stored messages to frontend event format
        formatted_messages = []
        for msg in messages:
            if msg.get("role") == "user":
                formatted_messages.append(
                    {
                        "role": "user",
                        "content": msg["content"],
                    }
                )
            elif msg.get("role") == "assistant":
                # Parse the stored event data if available
                if msg.get("event_data"):
                    try:
                        event_data = json.loads(msg["event_data"])
                        formatted_messages.append(event_data)
                    except (json.JSONDecodeError, KeyError, TypeError):
                        # Fallback if JSON parsing fails
                        formatted_messages.append(
                            {
                                "type": msg.get("event_type", "text"),
                                "content": msg["content"],
                            }
                        )
                else:
                    # No event_data, create a simple text event
                    formatted_messages.append(
                        {
                            "type": msg.get("event_type", "text"),
                            "content": msg["content"],
                        }
                    )

        return formatted_messages

    @app.get("/sessions")
    async def list_sessions(db: Database = Depends(get_db), _token: str = Depends(require_auth)):
        sessions = await db.list_sessions()
        return sessions

    @app.post("/sessions")
    async def create_session(
        body: CreateSessionRequest,
        request: Request,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        config = request.app.state.config
        adapter = app.state.adapter

        repo_path = ""
        model = ""
        append_system_prompt = ""
        repo_name = body.repo

        if repo_name and repo_name in config.repos:
            repo_config = config.repos[repo_name]
            repo_path = repo_config.path
            model = repo_config.model
            append_system_prompt = repo_config.append_system_prompt

        session_id = uuid.uuid4().hex
        name = body.name or f"{repo_name} session" if repo_name else "session"
        await db.create_session(session_id, name, repo_name)
        await db.save_message(session_id, body.message)

        await adapter.send(
            BackendMessage(
                kind="new_session",
                session_id=session_id,
                payload={
                    "message": body.message,
                    "repo_path": repo_path,
                    "model": model,
                    "append_system_prompt": append_system_prompt,
                },
            )
        )

        return {"session_id": session_id, "name": name, "repo": repo_name}

    @app.post("/sessions/{session_id}/msg")
    async def send_message(
        session_id: str,
        body: SendMessageRequest,
        request: Request,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        config = request.app.state.config
        adapter = app.state.adapter

        repo_path = ""
        model = ""
        append_system_prompt = ""
        repo_name = session.get("repo", "")

        if repo_name and repo_name in config.repos:
            repo_config = config.repos[repo_name]
            repo_path = repo_config.path
            model = repo_config.model
            append_system_prompt = repo_config.append_system_prompt

        await db.touch(session_id)
        await db.save_message(session_id, body.message)
        await db.update_status(session_id, "active")

        claude_sid = session.get("claude_session_id")

        await adapter.send(
            BackendMessage(
                kind="user_message",
                session_id=session_id,
                payload={
                    "message": body.message,
                    "repo_path": repo_path,
                    "resume_session_id": claude_sid,
                    "model": model,
                    "append_system_prompt": append_system_prompt,
                },
            )
        )

        return {"status": "streaming", "session_id": session_id}

    @app.get("/sessions/{session_id}/stream")
    async def stream_session(
        session_id: str,
        fresh: bool = Query(default=False),
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        bus: SessionBus = app.state.bus
        queue = bus.subscribe(session_id)

        # Drain stale events when reopening a session (e.g. navigated away and back)
        if fresh:
            while not queue.empty():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

        async def event_generator():
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=30.0)
                        yield {
                            "event": event.get("type", "message"),
                            "data": json.dumps(event),
                        }
                        # Stop streaming after final status
                        if event.get("type") == "status" and event.get("state") == "waiting":
                            break
                    except asyncio.TimeoutError:
                        # Send keepalive
                        yield {"event": "ping", "data": ""}
            finally:
                bus.unsubscribe(session_id, queue)

        return EventSourceResponse(event_generator())

    @app.post("/sessions/{session_id}/stop")
    async def stop_session(
        session_id: str,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        """Cancel current agent work but keep the session alive."""
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        await db.update_status(session_id, "idle")
        adapter = app.state.adapter
        await adapter.send(BackendMessage(kind="cancel", session_id=session_id))
        bus: SessionBus = app.state.bus
        await bus.publish(session_id, {"type": "status", "state": "waiting"})
        return {"status": "stopped"}

    @app.delete("/sessions/{session_id}")
    async def delete_session(
        session_id: str,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        await db.update_status(session_id, "terminated")
        # Clean up subscribers
        bus: SessionBus = app.state.bus
        bus.remove_session(session_id)
        adapter = app.state.adapter
        await adapter.send(BackendMessage(kind="cancel", session_id=session_id))
        return {"status": "terminated"}

    # -- Monitor --

    @app.get("/monitor/health")
    async def monitor_health(
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        result = {"warren": {"status": "ok"}}

        if settings.backend == "nanoclaw":
            import os
            db_path, _ = _nanoclaw_paths(settings, request.app.state.config)
            if os.path.exists(db_path):
                result["nanoclaw"] = {"status": "ok"}
            else:
                result["nanoclaw"] = {
                    "status": "unavailable",
                    "detail": "DB not found",
                }
        elif settings.backend == "orca":
            adapter = request.app.state.adapter
            from warren.adapters.orca import OrcaAdapter
            if isinstance(adapter, OrcaAdapter):
                result["orca"] = {
                    "status": "ok",
                    "active_terminal": adapter._active_terminal
                }
            else:
                result["orca"] = {"status": "unavailable"}
        else:
            adapter = request.app.state.adapter
            from warren.adapters.websocket import AgentWebSocketAdapter
            if isinstance(adapter, AgentWebSocketAdapter):
                result["agent_websocket"] = {
                    "status": "ok",
                    "connected_agents_count": len(adapter._active_connections)
                }
            else:
                result["agent_websocket"] = {"status": "unavailable"}
        return result

    @app.get("/monitor/agents")
    async def monitor_agents(
        request: Request,
        _token: str = Depends(require_auth),
    ):
        bus: SessionBus = request.app.state.bus
        return {"active_sessions": bus.active_sessions()}

    @app.get("/monitor/tasks")
    async def monitor_tasks(
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        if settings.backend != "nanoclaw":
            return {"tasks": []}

        db_path, _ = _nanoclaw_paths(settings, request.app.state.config)
        from warren.nanoclaw_db import NanoClawDbReader

        reader = NanoClawDbReader(db_path)
        tasks = await reader.list_tasks()
        return {"tasks": tasks}

    @app.post("/monitor/tasks/{task_id}/pause")
    async def pause_task(
        task_id: str,
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        if settings.backend != "nanoclaw":
            return {"status": "ignored", "reason": "Not supported on websocket backend"}

        _, ipc_dir = _nanoclaw_paths(settings, request.app.state.config)
        from warren.ipc import write_ipc_task

        write_ipc_task(
            ipc_dir=ipc_dir,
            group="warren",
            task_id=f"pause-{task_id}",
            payload={
                "type": "pause_task",
                "task_id": task_id,
                "owner_group": "warren",
            },
        )
        return {"status": "paused", "task_id": task_id}

    @app.post("/monitor/tasks/{task_id}/resume")
    async def resume_task(
        task_id: str,
        request: Request,
        _token: str = Depends(require_auth),
    ):
        settings = request.app.state.settings
        if settings.backend != "nanoclaw":
            return {"status": "ignored", "reason": "Not supported on websocket backend"}

        _, ipc_dir = _nanoclaw_paths(settings, request.app.state.config)
        from warren.ipc import write_ipc_task

        write_ipc_task(
            ipc_dir=ipc_dir,
            group="warren",
            task_id=f"resume-{task_id}",
            payload={
                "type": "resume_task",
                "task_id": task_id,
                "owner_group": "warren",
            },
        )
        return {"status": "resumed", "task_id": task_id}

    # -- NanoClaw internal callbacks (shared secret auth) --

    async def require_internal(request: Request):
        internal_secret = request.app.state.settings.internal_secret
        if not internal_secret:
            raise HTTPException(
                status_code=503,
                detail="Internal endpoints not configured (set WARREN_INTERNAL_SECRET)",
            )
        provided = request.headers.get("x-internal-secret", "")
        if not provided or not secrets.compare_digest(provided, internal_secret):
            raise HTTPException(status_code=403, detail="Invalid internal secret")

    @app.get("/internal/nanoclaw/config", dependencies=[Depends(require_internal)])
    async def nanoclaw_get_config(request: Request):
        config = request.app.state.config
        return config.model_dump()

    @app.put("/internal/nanoclaw/config", dependencies=[Depends(require_internal)])
    async def nanoclaw_update_config(request: Request):
        body = await request.json()
        settings = request.app.state.settings
        config = request.app.state.config

        if "commands" in body:
            config.commands = CommandsConfig(**body["commands"])
        if "max_concurrent_sessions" in body:
            config.max_concurrent_sessions = body["max_concurrent_sessions"]
        if "idle_timeout_minutes" in body:
            config.idle_timeout_minutes = body["idle_timeout_minutes"]
        if "workflows" in body:
            from warren.config import WorkflowConfig

            config.workflows = {
                name: WorkflowConfig(**wf)
                for name, wf in body["workflows"].items()
            }

        p = Path(settings.config)
        data = yaml.safe_load(p.read_text()) if p.exists() else {}
        data.update(config.model_dump())
        p.write_text(yaml.dump(data, default_flow_style=False))

        return config.model_dump()

    @app.post("/internal/nanoclaw/callback", dependencies=[Depends(require_internal)])
    async def nanoclaw_callback(
        request: Request, db: Database = Depends(get_db)
    ):
        body = await request.json()
        session_id = body.get("session_id")
        if not session_id:
            raise HTTPException(status_code=400, detail="Missing session_id")
        session = await db.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Unknown session")
        text = body.get("text", "")
        event_type = body.get("type", "text")

        bus: SessionBus = request.app.state.bus
        if event_type == "result":
            event_data = {
                "type": "result",
                "summary": text,
                "session_id": body.get("nanoclaw_session_id", ""),
            }
            await bus.publish(session_id, event_data)
            if text:
                await db.save_message(
                    session_id,
                    text,
                    role="assistant",
                    event_type="result",
                    event_data=json.dumps(event_data),
                )
        elif event_type == "tool":
            tool_name = body.get("tool", "")
            summary = body.get("summary", "")
            event_data = {
                "type": "tool",
                "tool": tool_name,
                "summary": summary,
            }
            await bus.publish(session_id, event_data)
            await db.save_message(
                session_id,
                f"{tool_name} {summary}",
                role="assistant",
                event_type="tool",
                event_data=json.dumps(event_data),
            )
        else:
            await bus.publish(session_id, {"type": "text", "content": text})
            if text:
                await db.save_message(
                    session_id,
                    text,
                    role="assistant",
                    event_type="text",
                    event_data=json.dumps({"type": "text", "content": text}),
                )
        return {"status": "ok"}

    @app.post("/internal/nanoclaw/typing", dependencies=[Depends(require_internal)])
    async def nanoclaw_typing(request: Request):
        body = await request.json()
        session_id = body.get("session_id")
        is_typing = body.get("is_typing", False)

        bus: SessionBus = request.app.state.bus
        state = "working" if is_typing else "waiting"
        await bus.publish(session_id, {"type": "status", "state": state})
        return {"status": "ok"}
    # -- Agent WebSocket --

    @app.websocket("/api/agent/ws")
    async def agent_websocket(websocket: WebSocket):
        adapter = websocket.app.state.adapter
        from warren.adapters.websocket import AgentWebSocketAdapter

        if not isinstance(adapter, AgentWebSocketAdapter):
            await websocket.accept()
            await websocket.close(code=1011, reason="Agent WebSocket backend adapter not active")
            return
        await adapter.handle_websocket(websocket)

    # -- Voice WebSocket --

    async def _handle_voice(websocket: WebSocket):
        await voice_handler(
            ws=websocket,
            bus=app.state.bus,
            db=app.state.db,
            adapter=app.state.adapter,
            config=app.state.config,
            voice_enabled=settings.voice_enabled,
        )

    # R1 connects to ws://<ip>:<port>/ (root path) after OpenClaw pairing
    @app.websocket("/")
    async def voice_ws_root(websocket: WebSocket):
        await _handle_voice(websocket)

    # Also available at /ws/voice for direct use
    @app.websocket("/ws/voice")
    async def voice_ws(websocket: WebSocket):
        await _handle_voice(websocket)

    # Prevent Cloudflare / WebView caching of creation files
    @app.middleware("http")
    async def creation_no_cache(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/creation"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response

    # Serve R1 Creation static files at /creation
    creation_candidates = [
        Path("/app/creation"),
        Path(__file__).parent.parent.parent.parent / "creation",
    ]
    for candidate in creation_candidates:
        if candidate.is_dir():
            app.mount(
                "/creation",
                StaticFiles(directory=str(candidate), html=True),
                name="creation",
            )
            break

    return app


app = create_app()
