"""FastAPI app, endpoints, SSE, auth middleware."""

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from warren.auth import confirm_pairing, generate_pairing_token, generate_qr_png
from warren.claude_runner import ClaudeRunner
from warren.config import Settings, load_config
from warren.db import Database

security = HTTPBearer(auto_error=False)


# -- Request models --

class ConfirmPairingRequest(BaseModel):
    pairing_token: str
    device_name: str


class CreateSessionRequest(BaseModel):
    repo: str
    message: str
    name: str | None = None


class SendMessageRequest(BaseModel):
    message: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory."""
    if settings is None:
        settings = Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.db_path)
        await db.initialize()
        app.state.db = db

        config = load_config(settings.config_path)
        app.state.config = config
        app.state.settings = settings

        app.state.runner = ClaudeRunner(
            claude_bin=settings.claude_bin,
            max_concurrent=config.max_concurrent_sessions,
        )

        yield

        await db.close()

    app = FastAPI(title="Warren", version="0.1.0", lifespan=lifespan)

    # -- Dependencies --

    async def get_db(request: Request) -> Database:
        return request.app.state.db

    async def require_auth(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
    ) -> str:
        if not credentials:
            raise HTTPException(status_code=401, detail="Missing authorization")
        db: Database = request.app.state.db
        if not await db.validate_device_token(credentials.credentials):
            raise HTTPException(status_code=401, detail="Invalid token")
        return credentials.credentials

    # -- Health --

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    # -- Pairing --

    @app.get("/pair")
    async def pair(db: Database = Depends(get_db)):
        token = await generate_pairing_token(db)
        return {"pairing_token": token}

    @app.get("/pair/qr")
    async def pair_qr(request: Request, db: Database = Depends(get_db)):
        token = await generate_pairing_token(db)
        server_url = str(request.base_url).rstrip("/")
        png = generate_qr_png(server_url, token)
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

    # -- Sessions --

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
        if body.repo not in config.repos:
            raise HTTPException(status_code=404, detail=f"Unknown repo: {body.repo}")
        # Stub — implemented in Task 6
        raise HTTPException(status_code=501, detail="Not yet implemented")

    @app.post("/sessions/{session_id}/msg")
    async def send_message(
        session_id: str,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        # Stub — implemented in Task 6
        raise HTTPException(status_code=501, detail="Not yet implemented")

    @app.get("/sessions/{session_id}/stream")
    async def stream_session(
        session_id: str,
        db: Database = Depends(get_db),
        _token: str = Depends(require_auth),
    ):
        # Stub — implemented in Task 6
        raise HTTPException(status_code=501, detail="Not yet implemented")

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
        return {"status": "terminated"}

    return app
