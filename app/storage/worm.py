"""WORM object storage: the SEC 17a-4(f)(2)(ii) "non-erasable, non-rewriteable"
path, implemented via S3 Object Lock in COMPLIANCE mode.

In COMPLIANCE mode, an object's retention cannot be shortened or removed by
*any* principal -- including the bucket owner / root credentials -- until
``retain_until`` passes. That is the actual regulatory guarantee; this
module's job is to make sure every write goes through that path and that
nothing here quietly downgrades it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from botocore.exceptions import ClientError

from app.config import settings


class BucketNotLockEnabledError(RuntimeError):
    """Raised when the configured bucket already exists but was not created
    with Object Lock enabled. Object Lock can only be turned on at bucket
    creation time -- there is no in-place upgrade -- so this is a hard
    failure requiring the bucket to be recreated (or MINIO_BUCKET pointed
    at a fresh name).
    """


class WormObjectNotFoundError(RuntimeError):
    pass


def ensure_bucket(client, bucket: str) -> None:
    """Idempotent bootstrap: create the bucket WITH Object Lock enabled if
    it doesn't exist; if it already exists, verify Object Lock is actually
    on (fail loudly rather than silently storing "WORM" documents in a
    bucket that isn't actually locked).
    """
    try:
        client.head_bucket(Bucket=bucket)
        exists = True
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status == 404:
            exists = False
        else:
            raise

    if not exists:
        client.create_bucket(Bucket=bucket, ObjectLockEnabledForBucket=True)
        return

    try:
        config = client.get_object_lock_configuration(Bucket=bucket)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in ("ObjectLockConfigurationNotFoundError",):
            raise BucketNotLockEnabledError(
                f"Bucket '{bucket}' exists but was not created with Object Lock enabled. "
                "Object Lock cannot be enabled retroactively -- delete the bucket and let "
                "the app recreate it, or point MINIO_BUCKET at a new bucket name."
            ) from exc
        raise
    else:
        status = config.get("ObjectLockConfiguration", {}).get("ObjectLockEnabled")
        if status != "Enabled":
            raise BucketNotLockEnabledError(f"Bucket '{bucket}' has Object Lock configuration but it is not Enabled.")


@dataclass(frozen=True)
class PutWormResult:
    object_key: str
    etag: str
    sha256: str
    size_bytes: int
    retain_until: datetime


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def put_worm_object(
    client,
    *,
    bucket: str,
    key: str,
    data: bytes,
    content_type: str,
    sha256: str | None = None,
    retention_days: int | None = None,
    legal_hold: bool | None = None,
) -> PutWormResult:
    """Write an object under COMPLIANCE-mode retention. Retention is set
    per-object (not via a bucket-wide default) so every write is explicit
    and auditable at the call site.

    ``sha256`` may be passed in if the caller already computed it (e.g. to
    build the object key beforehand) to avoid hashing the payload twice.
    """
    retention_days = settings.retention_days if retention_days is None else retention_days
    legal_hold = settings.legal_hold_on_upload if legal_hold is None else legal_hold

    retain_until = datetime.now(timezone.utc) + timedelta(days=retention_days)
    sha256 = sha256 or compute_sha256(data)

    put_kwargs = {
        "Bucket": bucket,
        "Key": key,
        "Body": data,
        "ContentType": content_type,
        "ContentLength": len(data),
        "ObjectLockMode": settings.retention_mode,
        "ObjectLockRetainUntilDate": retain_until,
    }
    if legal_hold:
        put_kwargs["ObjectLockLegalHoldStatus"] = "ON"

    response = client.put_object(**put_kwargs)
    etag = response["ETag"].strip('"')

    return PutWormResult(
        object_key=key,
        etag=etag,
        sha256=sha256,
        size_bytes=len(data),
        retain_until=retain_until,
    )


@dataclass(frozen=True)
class WormObjectHead:
    etag: str
    size_bytes: int
    content_type: str
    lock_mode: str | None
    retain_until: datetime | None
    legal_hold: bool


def head_worm_object(client, *, bucket: str, key: str) -> WormObjectHead:
    try:
        response = client.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in ("404", "NoSuchKey", "NotFound"):
            raise WormObjectNotFoundError(f"Object not found: {bucket}/{key}") from exc
        raise

    return WormObjectHead(
        etag=response["ETag"].strip('"'),
        size_bytes=response["ContentLength"],
        content_type=response.get("ContentType", "application/octet-stream"),
        lock_mode=response.get("ObjectLockMode"),
        retain_until=response.get("ObjectLockRetainUntilDate"),
        legal_hold=response.get("ObjectLockLegalHoldStatus") == "ON",
    )


def get_worm_object(client, *, bucket: str, key: str) -> bytes:
    try:
        response = client.get_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in ("404", "NoSuchKey", "NotFound"):
            raise WormObjectNotFoundError(f"Object not found: {bucket}/{key}") from exc
        raise
    return response["Body"].read()
