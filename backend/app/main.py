"""FastAPI application: wiring only — lifespan, middleware, routers."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.middleware import MaxBodySizeMiddleware
from app.db import dispose_db, init_db
from app.ingest import vectorstore
from app.parsers import probe_parser

settings = get_settings()
logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

#: Headroom over `max_upload_bytes` for multipart boundaries and form fields,
#: so a file right at the limit is judged by the exact check in the service.
MULTIPART_OVERHEAD_BYTES = 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Starting %s (env=%s)", settings.app_name, settings.environment)

    await init_db()

    parser = probe_parser()
    if parser.ready:
        logger.info("Parser ready: %s (%s)", parser.parser, parser.detail)
    else:
        logger.warning("Parser not ready: %s", parser.detail)

    store = await vectorstore.health()
    if store.get("reachable"):
        logger.info(
            "Qdrant ready (%s): collection=%s points=%s",
            store.get("mode"),
            store.get("collection"),
            store.get("points"),
        )
    else:
        logger.warning("Qdrant not reachable: %s", store.get("detail"))

    yield

    await dispose_db()
    logger.info("Shutting down")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="Question answering over company annual reports, with cited and verified figures",
        lifespan=lifespan,
    )

    # The last middleware added is the outermost. CORS goes outside the size
    # limit so a 413 still carries CORS headers and the browser can read it.
    app.add_middleware(
        MaxBodySizeMiddleware,
        max_bytes=settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.app_port,
        reload=True,
        log_config=None,
        log_level=None,
    )
