"""FastAPI application factory.

On startup, bootstraps the MinIO bucket with Object Lock enabled (failing
loudly if a pre-existing bucket lacks it -- see
``app.storage.worm.ensure_bucket``). This is the one piece of state that
must exist before any upload can succeed.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import settings
from app.errors import register_exception_handlers
from app.logging import configure_logging
from app.storage.client import get_s3_client
from app.storage.worm import ensure_bucket


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    client = get_s3_client()
    ensure_bucket(client, settings.minio_bucket)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Hybrid WORM Document Storage",
        description=(
            "SEC 17a-4(f) hybrid-compliance POC: MinIO Object Lock (COMPLIANCE mode) "
            "for immutable storage, plus a hash-chained, append-only Postgres audit "
            "trail. See README.md for the compliance-to-implementation mapping."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)

    return app


app = create_app()
