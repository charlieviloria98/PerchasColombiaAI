"""Punto de entrada: ``create_app()`` (sin efectos al importar) y arranque con uvicorn."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app import __version__
from app.api import csrf, health
from app.core.clock import Clock, SystemClock
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging, teardown_logging
from app.core.security import SecurityMiddleware, generate_csrf_token
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, clock: Clock | None = None) -> FastAPI:
    """Fábrica de la aplicación. Importar este módulo no tiene efectos secundarios."""
    settings = settings or get_settings()
    settings.ensure_dirs()
    engine = create_db_engine(settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.logs_dir)
        logger.info("Iniciando Perchas Colombia AI", extra={"version": __version__})
        upgrade_to_head(engine)
        try:
            yield
        finally:
            logger.info("Deteniendo Perchas Colombia AI")
            engine.dispose()
            teardown_logging()

    app = FastAPI(
        title="Perchas Colombia AI",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,  # la UI de Swagger carga recursos de CDN, bloqueados por la CSP
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.clock = clock or SystemClock()
    app.state.csrf_token = generate_csrf_token()

    register_error_handlers(app)
    # Sin CORSMiddleware a propósito: el panel se sirve desde el mismo origen.
    app.add_middleware(
        SecurityMiddleware,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
        csrf_token=app.state.csrf_token,
    )
    app.include_router(health.router)
    app.include_router(csrf.router)
    return app


def run() -> None:
    """Levanta uvicorn en 127.0.0.1:<puerto>. El host NO es configurable."""
    settings = get_settings()
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_config=None,
        proxy_headers=False,
        server_header=False,
    )


if __name__ == "__main__":
    run()
