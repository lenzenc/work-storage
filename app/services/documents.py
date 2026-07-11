"""Document upload / version orchestration -- this is where the hybrid seam
lives: every write is a WORM object PLUS a chained audit event, committed
atomically.

Ordering matters: the WORM object is written to MinIO *before* the database
transaction opens. If the DB transaction then fails, the object is already
immutably locked (harmless orphan, detectable by a reconciliation sweep)
but no version/audit row will ever claim an object that wasn't durably
written. The version row and its audit event are written in the SAME DB
transaction, so the audit trail can never reference a version that doesn't
exist (or vice versa).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import audit_repo
from app.db.models import Document, DocumentVersion
from app.errors import NotFoundError
from app.schemas.documents import DocumentDetail, DocumentSummary, VersionDetail
from app.storage import worm
from app.storage.keys import build_object_key


def _ensure_household(session: Session, household_id: str) -> None:
    session.execute(
        text("INSERT INTO households (household_id) VALUES (:h) ON CONFLICT (household_id) DO NOTHING"),
        {"h": household_id},
    )


@dataclass(frozen=True)
class UploadInput:
    filename: str
    content_type: str
    data: bytes


def create_document(
    session: Session,
    s3_client,
    bucket: str,
    *,
    household_id: str,
    title: str,
    doc_type: str | None,
    upload: UploadInput,
    actor: str,
) -> Document:
    """Create a new logical document with its first version (v1)."""
    _ensure_household(session, household_id)

    document_id = uuid.uuid4()
    version_no = 1
    sha256 = worm.compute_sha256(upload.data)
    object_key = build_object_key(
        household_id=household_id, document_id=document_id, version_no=version_no, sha256=sha256, filename=upload.filename
    )

    put_result = worm.put_worm_object(
        s3_client, bucket=bucket, key=object_key, data=upload.data, content_type=upload.content_type, sha256=sha256
    )

    document = Document(id=document_id, household_id=household_id, title=title, doc_type=doc_type)
    session.add(document)
    session.flush()

    version = DocumentVersion(
        document_id=document_id,
        version_no=version_no,
        object_key=put_result.object_key,
        object_etag=put_result.etag,
        sha256=put_result.sha256,
        size_bytes=put_result.size_bytes,
        content_type=upload.content_type,
        filename=upload.filename,
        retention_mode="COMPLIANCE",
        retain_until=put_result.retain_until,
        uploaded_by=actor,
    )
    session.add(version)
    session.flush()

    document.current_version_id = version.id
    session.flush()

    audit_repo.append_event(
        session,
        event_type="DOCUMENT_CREATED",
        actor=actor,
        household_id=household_id,
        document_id=document_id,
        version_id=version.id,
        object_key=put_result.object_key,
        object_etag=put_result.etag,
        object_sha256=put_result.sha256,
        retain_until=put_result.retain_until,
        payload={
            "title": title,
            "doc_type": doc_type,
            "filename": upload.filename,
            "content_type": upload.content_type,
            "size_bytes": put_result.size_bytes,
            "version_no": version_no,
        },
    )
    audit_repo.append_event(
        session,
        event_type="VERSION_UPLOADED",
        actor=actor,
        household_id=household_id,
        document_id=document_id,
        version_id=version.id,
        object_key=put_result.object_key,
        object_etag=put_result.etag,
        object_sha256=put_result.sha256,
        retain_until=put_result.retain_until,
        payload={
            "version_no": version_no,
            "filename": upload.filename,
            "content_type": upload.content_type,
            "size_bytes": put_result.size_bytes,
        },
    )

    return document


def add_version(
    session: Session,
    s3_client,
    bucket: str,
    *,
    document_id: uuid.UUID,
    upload: UploadInput,
    actor: str,
) -> DocumentVersion:
    """Upload a new, immutable version of an existing logical document.
    Prior versions are never touched -- this only ever adds a row and a new
    WORM object."""
    document = session.get(Document, document_id)
    if document is None:
        raise NotFoundError(f"Document not found: {document_id}")

    last_version_no = session.execute(
        text("SELECT COALESCE(MAX(version_no), 0) FROM document_versions WHERE document_id = :doc_id"),
        {"doc_id": document_id},
    ).scalar_one()
    version_no = last_version_no + 1

    sha256 = worm.compute_sha256(upload.data)
    object_key = build_object_key(
        household_id=document.household_id,
        document_id=document_id,
        version_no=version_no,
        sha256=sha256,
        filename=upload.filename,
    )

    put_result = worm.put_worm_object(
        s3_client, bucket=bucket, key=object_key, data=upload.data, content_type=upload.content_type, sha256=sha256
    )

    version = DocumentVersion(
        document_id=document_id,
        version_no=version_no,
        object_key=put_result.object_key,
        object_etag=put_result.etag,
        sha256=put_result.sha256,
        size_bytes=put_result.size_bytes,
        content_type=upload.content_type,
        filename=upload.filename,
        retention_mode="COMPLIANCE",
        retain_until=put_result.retain_until,
        uploaded_by=actor,
    )
    session.add(version)
    session.flush()

    document.current_version_id = version.id
    session.flush()

    audit_repo.append_event(
        session,
        event_type="VERSION_UPLOADED",
        actor=actor,
        household_id=document.household_id,
        document_id=document_id,
        version_id=version.id,
        object_key=put_result.object_key,
        object_etag=put_result.etag,
        object_sha256=put_result.sha256,
        retain_until=put_result.retain_until,
        payload={
            "version_no": version_no,
            "filename": upload.filename,
            "content_type": upload.content_type,
            "size_bytes": put_result.size_bytes,
        },
    )

    return version


def _to_summary(document: Document) -> DocumentSummary:
    current = document.current_version
    return DocumentSummary(
        id=document.id,
        household_id=document.household_id,
        title=document.title,
        doc_type=document.doc_type,
        current_version_no=current.version_no if current else None,
        current_sha256=current.sha256 if current else None,
        version_count=len(document.versions),
        created_at=document.created_at,
    )


def list_documents(session: Session, household_id: str) -> list[DocumentSummary]:
    documents = (
        session.query(Document).filter(Document.household_id == household_id).order_by(Document.created_at).all()
    )
    return [_to_summary(d) for d in documents]


def get_document_detail(session: Session, document_id: uuid.UUID) -> DocumentDetail:
    document = session.get(Document, document_id)
    if document is None:
        raise NotFoundError(f"Document not found: {document_id}")
    summary = _to_summary(document)
    versions = [VersionDetail.model_validate(v) for v in document.versions]
    return DocumentDetail(**summary.model_dump(), versions=versions)


def list_versions(session: Session, document_id: uuid.UUID) -> list[VersionDetail]:
    document = session.get(Document, document_id)
    if document is None:
        raise NotFoundError(f"Document not found: {document_id}")
    return [VersionDetail.model_validate(v) for v in document.versions]


def get_version(session: Session, document_id: uuid.UUID, version_no: int) -> DocumentVersion:
    version = (
        session.query(DocumentVersion)
        .filter(DocumentVersion.document_id == document_id, DocumentVersion.version_no == version_no)
        .one_or_none()
    )
    if version is None:
        raise NotFoundError(f"Version {version_no} not found for document {document_id}")
    return version


def download_version(
    session: Session,
    s3_client,
    bucket: str,
    *,
    document_id: uuid.UUID,
    version_no: int,
    actor: str,
) -> tuple[bytes, DocumentVersion]:
    version = get_version(session, document_id, version_no)
    document = session.get(Document, document_id)
    assert document is not None  # FK guarantees this

    data = worm.get_worm_object(s3_client, bucket=bucket, key=version.object_key)

    audit_repo.append_event(
        session,
        event_type="DOCUMENT_DOWNLOADED",
        actor=actor,
        household_id=document.household_id,
        document_id=document_id,
        version_id=version.id,
        object_key=version.object_key,
        object_etag=version.object_etag,
        object_sha256=version.sha256,
        retain_until=version.retain_until,
        payload={"version_no": version_no, "filename": version.filename},
    )

    return data, version
