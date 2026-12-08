"""NeuroRoute FastAPI application."""
from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.chat import router as chat_router
from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.container import AppState
from app.core.security import BodySizeLimitMiddleware, RateLimitMiddleware

log = logging.getLogger("neuroroute")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.neuro = AppState(settings)
        log.info("NeuroRoute started with %d models", len(app.state.neuro.registry))
        yield
        app.state.neuro.persist_learning()

    app = FastAPI(title="NeuroRoute", version="1.0.0", description="Self-optimizing AI inference gateway", lifespan=lifespan)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"],
    )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        return JSONResponse({"error": "http_error", "detail": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse({"error": "validation_error", "detail": errors}, status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        ref = uuid.uuid4().hex[:8]
        log.exception("unhandled error ref=%s", ref)  # details stay in server logs
        return JSONResponse({"error": "internal_error", "detail": "Unexpected server error.", "ref": ref}, status_code=500)

    app.include_router(router)
    app.include_router(chat_router)

    @app.get("/")
    async def root():
        return {"name": "NeuroRoute", "docs": "/docs", "api": "/api/v1", "chat": "/api/chat"}

    return app


app = create_app()
