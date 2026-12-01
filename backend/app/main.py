"""FastAPI application entrypoint and factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    agents,
    analysis,
    context,
    files,
    git,
    health,
    patches,
    projects,
    terminal,
    tests_validation,
    ws,
)
from app.api.dependencies import build_service_container
from app.api.errors import register_exception_handlers
from app.config.settings import Settings, get_settings
from app.utils.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = custom_settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        logger.info("Starting %s v%s (Phase 3)", settings.app_name, settings.app_version)
        yield
        logger.info("Shutting down %s", settings.app_name)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Phase 3 Multi-Agent CI Gatekeeper IDE with Logic Bug Analysis.",
        lifespan=lifespan,
    )

    app.state.container = build_service_container(settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    api_prefix = settings.api_prefix
    app.include_router(health.router, prefix=api_prefix)
    app.include_router(projects.router, prefix=api_prefix)
    app.include_router(files.router, prefix=api_prefix)
    app.include_router(git.router, prefix=api_prefix)
    app.include_router(terminal.router, prefix=api_prefix)
    app.include_router(agents.router, prefix=api_prefix)
    app.include_router(context.router, prefix=api_prefix)
    app.include_router(analysis.router, prefix=api_prefix)
    app.include_router(patches.router, prefix=api_prefix)
    app.include_router(tests_validation.router, prefix=api_prefix)
    app.include_router(ws.router)

    return app


app = create_app()
