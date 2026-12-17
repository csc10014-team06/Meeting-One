"""MeetingOne backend: FastAPI app factory.

    uvicorn backend.app:app --host 127.0.0.1 --port 8000      (from meetingone/)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete

from .api import (ask, auth, avatar, errors, export, flags, meetings, my_tasks, notifications, plans, projects,
                  search, tasks, transcript, users, voice)
from .db import models as m
from .db.session import Database, upgrade
from .services import directory, quota, security
from .services.jobs import JobRunner
from .services.mail import Mailer
from .services.pipeline_adapter import PipelineAdapter, make_adapter
from .settings import Settings, get_settings

log = logging.getLogger("meetingone")
API = "/api/v1"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def create_app(settings: Settings | None = None, adapter: PipelineAdapter | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        upgrade(settings.db_url)
        log.warning("AI pipeline: %s (%s)", app.state.adapter.name.upper(), settings.pipeline_reason or "set in code")
        with app.state.db.session() as s:
            s.execute(delete(m.SessionRow).where(m.SessionRow.expires_at < m.now_iso()))
        app.state.jobs.recover()  # meetings interrupted by a restart -> failed, the host can retry
        app.state.mailer.start()
        yield
        app.state.mailer.stop()
        app.state.jobs.shutdown()

    app = FastAPI(title="MeetingOne API", version="0.2.0", lifespan=lifespan,
                  docs_url=f"{API}/docs", openapi_url=f"{API}/openapi.json")
    app.state.settings = settings
    app.state.db = Database(settings.db_url)
    app.state.adapter = adapter or make_adapter(settings)
    app.state.login_limiter = security.LoginLimiter(settings.login_max_failures, settings.login_window_s)
    app.state.login_ip_limiter = security.LoginLimiter(settings.login_ip_max_failures, settings.login_window_s)
    app.state.signup_limiter = security.LoginLimiter(settings.signup_per_ip_per_hour, 3600)
    app.state.introductions = directory.Introductions()
    app.state.usage_book = quota.UsageBook()
    app.state.jobs = JobRunner(app.state.db, app.state.adapter, settings)
    app.state.mailer = Mailer(app.state.db, settings)
    errors.install(app)

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        """State-changing requests from another site are refused (with SameSite=Lax this is enough on localhost)."""
        origin = request.headers.get("origin")
        if request.method in UNSAFE and origin and origin not in settings.allowed_origins:
            return JSONResponse(errors.body("forbidden", "cross-site request refused"), status_code=403)
        return await call_next(request)

    api = APIRouter(prefix=API)

    @api.get("/health", tags=["Meetings"])
    def health():
        return {"ok": True, "pipeline": app.state.adapter.name, "pipeline_reason": settings.pipeline_reason,
                "signup_open": settings.signup_open, "private_directory": settings.private_directory}

    for r in routers():
        api.include_router(r)
    app.include_router(api)
    extend(app)
    return app


def routers() -> list[APIRouter]:
    return [auth.router, users.router, voice.router, avatar.router, meetings.router, plans.router, transcript.router,
            tasks.router, my_tasks.router, projects.router, flags.router, notifications.router, search.router,
            ask.router, export.router]


def extend(app: FastAPI) -> None:
    """Demo mode: serve the built frontend (npm run build -> frontend/dist) from the same origin, so one command
    starts everything. Deep links (/meetings/...) get index.html; /api is never shadowed; var/ is never served."""
    dist = app.state.settings.frontend_dist
    index = dist / "index.html"
    if not index.is_file():
        return
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse(errors.body("not_found", "no such endpoint"), status_code=404)
        f = (root / path).resolve()
        if path and f.is_file() and f.is_relative_to(root):
            return FileResponse(f)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def __getattr__(name: str):
    # `uvicorn backend.app:app` builds the app lazily, so importing this module (tests) has no side effects
    if name == "app":
        logging.basicConfig(level=logging.INFO)
        return create_app()
    raise AttributeError(name)
