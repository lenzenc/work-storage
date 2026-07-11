from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Path, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import get_bucket_name, get_db, get_storage_client
from app.errors import PayloadTooLargeError
from app.schemas.documents import HOUSEHOLD_ID_PATTERN, DocumentDetail, DocumentSummary, VersionDetail
from app.security.actor import require_actor_id
from app.services import documents as documents_service
from app.services.documents import UploadInput

router = APIRouter(tags=["documents"])


async def _read_upload(file: UploadFile) -> UploadInput:
    data = await file.read()
    if len(data) > settings.app_max_upload_bytes:
        raise PayloadTooLargeError(
            f"Upload of {len(data)} bytes exceeds APP_MAX_UPLOAD_BYTES ({settings.app_max_upload_bytes})."
        )
    return UploadInput(
        filename=file.filename or "document",
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )


@router.post("/households/{household_id}/documents", response_model=DocumentDetail, status_code=201)
async def upload_document(
    household_id: str = Path(pattern=HOUSEHOLD_ID_PATTERN),
    title: str = Form(...),
    doc_type: str | None = Form(default=None),
    file: UploadFile = File(...),
    actor: str = Depends(require_actor_id),
    session: Session = Depends(get_db),
    s3_client=Depends(get_storage_client),
    bucket: str = Depends(get_bucket_name),
) -> DocumentDetail:
    upload = await _read_upload(file)
    document = documents_service.create_document(
        session, s3_client, bucket, household_id=household_id, title=title, doc_type=doc_type, upload=upload, actor=actor
    )
    session.flush()
    return documents_service.get_document_detail(session, document.id)


@router.post("/documents/{document_id}/versions", response_model=VersionDetail, status_code=201)
async def upload_version(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    actor: str = Depends(require_actor_id),
    session: Session = Depends(get_db),
    s3_client=Depends(get_storage_client),
    bucket: str = Depends(get_bucket_name),
) -> VersionDetail:
    upload = await _read_upload(file)
    version = documents_service.add_version(session, s3_client, bucket, document_id=document_id, upload=upload, actor=actor)
    return VersionDetail.model_validate(version)


@router.get("/households/{household_id}/documents", response_model=list[DocumentSummary])
def list_household_documents(
    household_id: str = Path(pattern=HOUSEHOLD_ID_PATTERN),
    session: Session = Depends(get_db),
) -> list[DocumentSummary]:
    return documents_service.list_documents(session, household_id)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: uuid.UUID, session: Session = Depends(get_db)) -> DocumentDetail:
    return documents_service.get_document_detail(session, document_id)


@router.get("/documents/{document_id}/versions", response_model=list[VersionDetail])
def list_document_versions(document_id: uuid.UUID, session: Session = Depends(get_db)) -> list[VersionDetail]:
    return documents_service.list_versions(session, document_id)


@router.get("/documents/{document_id}/versions/{version_no}/content")
def download_version_content(
    document_id: uuid.UUID,
    version_no: int,
    actor: str = Depends(require_actor_id),
    session: Session = Depends(get_db),
    s3_client=Depends(get_storage_client),
    bucket: str = Depends(get_bucket_name),
) -> Response:
    data, version = documents_service.download_version(
        session, s3_client, bucket, document_id=document_id, version_no=version_no, actor=actor
    )
    return Response(
        content=data,
        media_type=version.content_type,
        headers={"Content-Disposition": f'attachment; filename="{version.filename}"'},
    )
