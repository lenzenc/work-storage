from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.deps import get_bucket_name, get_db, get_storage_client

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(
    session: Session = Depends(get_db),
    s3_client=Depends(get_storage_client),
    bucket: str = Depends(get_bucket_name),
) -> dict:
    db_ok = False
    minio_ok = False
    lock_enabled = False

    try:
        session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    try:
        s3_client.head_bucket(Bucket=bucket)
        minio_ok = True
        config = s3_client.get_object_lock_configuration(Bucket=bucket)
        lock_enabled = config.get("ObjectLockConfiguration", {}).get("ObjectLockEnabled") == "Enabled"
    except Exception:
        pass

    status = "ok" if (db_ok and minio_ok and lock_enabled) else "degraded"
    return {
        "status": status,
        "database": "ok" if db_ok else "unreachable",
        "storage": "ok" if minio_ok else "unreachable",
        "object_lock_enabled": lock_enabled,
    }
