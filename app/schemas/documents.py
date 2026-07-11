from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# household_id is a client-supplied key identifier used directly as a
# Postgres primary key and as a segment of every WORM object key, so it is
# restricted to a conservative safe character set.
HOUSEHOLD_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class VersionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_no: int
    object_key: str
    object_etag: str
    sha256: str
    size_bytes: int
    content_type: str
    filename: str
    retention_mode: str
    retain_until: datetime
    uploaded_by: str
    created_at: datetime


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    household_id: str
    title: str
    doc_type: str | None
    current_version_no: int | None
    current_sha256: str | None
    version_count: int
    created_at: datetime


class DocumentDetail(DocumentSummary):
    versions: list[VersionDetail]


class UploadFormMeta(BaseModel):
    """Non-file multipart fields for a document upload."""

    title: str = Field(min_length=1, max_length=300)
    doc_type: str | None = Field(default=None, max_length=100)
