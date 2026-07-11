from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.deps import get_bucket_name, get_db, get_storage_client
from app.schemas.audit import AuditEventOut, ReconcileResultOut, VerifyResultOut
from app.services import audit as audit_service
from app.services import reconcile as reconcile_service

router = APIRouter(tags=["audit"])


@router.get("/audit/events", response_model=list[AuditEventOut])
def list_audit_events(
    household_id: str | None = None,
    document_id: uuid.UUID | None = None,
    event_type: str | None = None,
    after_seq: int | None = None,
    limit: int = 100,
    session: Session = Depends(get_db),
) -> list[AuditEventOut]:
    events = audit_service.list_events(
        session,
        household_id=household_id,
        document_id=document_id,
        event_type=event_type,
        after_seq=after_seq,
        limit=limit,
    )
    return [AuditEventOut.model_validate(e) for e in events]


@router.get("/audit/verify", response_model=VerifyResultOut)
def verify_audit_chain(session: Session = Depends(get_db)) -> VerifyResultOut:
    result = audit_service.verify(session)
    return VerifyResultOut(
        valid=result.valid, events_checked=result.events_checked, first_bad_seq=result.first_bad_seq, reason=result.reason
    )


@router.post(
    "/documents/{document_id}/versions/{version_no}/reconcile",
    response_model=ReconcileResultOut,
)
def reconcile_version(
    document_id: uuid.UUID,
    version_no: int,
    deep: bool = Query(default=False, description="Also download and re-hash the object content."),
    session: Session = Depends(get_db),
    s3_client=Depends(get_storage_client),
    bucket: str = Depends(get_bucket_name),
) -> ReconcileResultOut:
    return reconcile_service.reconcile_version(
        session, s3_client, bucket, document_id=document_id, version_no=version_no, deep=deep
    )
