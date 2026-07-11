"""FastAPI dependency wiring."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.config import settings
from app.db.engine import get_session as _get_session
from app.storage.client import get_s3_client


def get_db() -> Iterator[Session]:
    yield from _get_session()


def get_storage_client():
    return get_s3_client()


def get_bucket_name() -> str:
    return settings.minio_bucket
