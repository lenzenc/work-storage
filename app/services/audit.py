"""Read-side audit trail queries + chain verification."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.db import audit_repo
from app.db.models import AuditEvent

MAX_LIMIT = 500


def list_events(
    session: Session,
    *,
    household_id: str | None = None,
    document_id: uuid.UUID | None = None,
    event_type: str | None = None,
    after_seq: int | None = None,
    limit: int = 100,
) -> list[AuditEvent]:
    limit = min(max(limit, 1), MAX_LIMIT)
    query = session.query(AuditEvent)
    if household_id is not None:
        query = query.filter(AuditEvent.household_id == household_id)
    if document_id is not None:
        query = query.filter(AuditEvent.document_id == document_id)
    if event_type is not None:
        query = query.filter(AuditEvent.event_type == event_type)
    if after_seq is not None:
        query = query.filter(AuditEvent.seq > after_seq)
    return query.order_by(AuditEvent.seq.asc()).limit(limit).all()


def verify(session: Session) -> audit_repo.VerifyResult:
    return audit_repo.verify_chain(session)
