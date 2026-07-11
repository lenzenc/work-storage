from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    id: uuid.UUID
    event_type: str
    actor: str
    household_id: str | None
    document_id: uuid.UUID | None
    version_id: uuid.UUID | None
    object_key: str | None
    object_etag: str | None
    object_sha256: str | None
    retain_until: datetime | None
    occurred_at: datetime
    payload: dict[str, Any]
    prev_hash: str
    row_hash: str


class VerifyResultOut(BaseModel):
    valid: bool
    events_checked: int
    first_bad_seq: int | None = None
    reason: str | None = None


class ReconcileChecks(BaseModel):
    etag_match: bool
    sha256_match: bool | None
    retention_present: bool
    retain_until_match: bool


class ReconcileLive(BaseModel):
    etag: str
    retain_until: datetime | None
    object_lock_mode: str | None


class ReconcileRecorded(BaseModel):
    etag: str
    sha256: str
    retain_until: datetime


class ReconcileResultOut(BaseModel):
    version_no: int
    object_key: str
    matches: bool
    checks: ReconcileChecks
    live: ReconcileLive
    recorded: ReconcileRecorded
