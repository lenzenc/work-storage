"""The hybrid cross-check: prove the live WORM object still matches what
the tamper-evident audit trail recorded at write time.

This is what makes "hybrid" more than two subsystems running side by
side: the audit trail records object_etag/object_sha256/retain_until for
every version, so at any point we can go back to MinIO, ask what's
actually stored right now, and compare. If someone tampered with the
Postgres metadata, this catches it (etag/sha256 won't match); if someone
tampered with the object, COMPLIANCE-mode Object Lock should have refused
the write in the first place, and this would still show a sha256 mismatch
if a mutation somehow got through.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.schemas.audit import ReconcileChecks, ReconcileLive, ReconcileRecorded, ReconcileResultOut
from app.services.documents import get_version
from app.storage import worm


def reconcile_version(
    session: Session,
    s3_client,
    bucket: str,
    *,
    document_id: uuid.UUID,
    version_no: int,
    deep: bool = False,
) -> ReconcileResultOut:
    version = get_version(session, document_id, version_no)

    try:
        head = worm.head_worm_object(s3_client, bucket=bucket, key=version.object_key)
    except worm.WormObjectNotFoundError:
        return ReconcileResultOut(
            version_no=version.version_no,
            object_key=version.object_key,
            matches=False,
            checks=ReconcileChecks(
                etag_match=False, sha256_match=None, retention_present=False, retain_until_match=False
            ),
            live=ReconcileLive(etag="", retain_until=None, object_lock_mode=None),
            recorded=ReconcileRecorded(
                etag=version.object_etag, sha256=version.sha256, retain_until=version.retain_until
            ),
        )

    etag_match = head.etag == version.object_etag
    retention_present = head.lock_mode is not None and head.retain_until is not None
    retain_until_match = (
        head.retain_until is not None
        and abs((head.retain_until - version.retain_until).total_seconds()) < 1
    )

    sha256_match: bool | None = None
    if deep:
        data = worm.get_worm_object(s3_client, bucket=bucket, key=version.object_key)
        sha256_match = worm.compute_sha256(data) == version.sha256

    matches = etag_match and retention_present and retain_until_match and (sha256_match is not False)

    return ReconcileResultOut(
        version_no=version.version_no,
        object_key=version.object_key,
        matches=matches,
        checks=ReconcileChecks(
            etag_match=etag_match,
            sha256_match=sha256_match,
            retention_present=retention_present,
            retain_until_match=retain_until_match,
        ),
        live=ReconcileLive(etag=head.etag, retain_until=head.retain_until, object_lock_mode=head.lock_mode),
        recorded=ReconcileRecorded(etag=version.object_etag, sha256=version.sha256, retain_until=version.retain_until),
    )
