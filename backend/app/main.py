from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import init_db
from app.errors import api_error
from app.routers import admin, auth, chat, health, jobs, memory, models, queue
from app.security.middleware import SecurityMiddleware


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    init_db(settings)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Local AI Studio", version="0.1.0", lifespan=lifespan)
    app.add_middleware(SecurityMiddleware)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return api_error(exc.status_code, exc.detail["code"], exc.detail.get("message", "Error"))
        return api_error(exc.status_code, "HTTP_ERROR", str(exc.detail))

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(models.router)
    app.include_router(queue.router)
    app.include_router(jobs.router)
    app.include_router(chat.router)
    app.include_router(memory.router)
    app.include_router(admin.router)

    settings = get_settings()
    dist_dir = settings.frontend_dist_dir
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return api_error(404, "NOT_FOUND", "API route not found.")
            candidate = dist_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
