"""boto3 S3 client factory, pointed at MinIO for local dev.

boto3 is used (rather than the ``minio`` SDK) specifically because it
exposes Object Lock as native ``put_object``/``head_object`` parameters
(``ObjectLockMode``, ``ObjectLockRetainUntilDate``,
``ObjectLockLegalHoldStatus``) -- the exact same client code works
unchanged against real AWS S3 in production; only ``endpoint_url``
changes.
"""

from __future__ import annotations

from functools import lru_cache

import boto3
from botocore.client import Config as BotoConfig

from app.config import settings


@lru_cache(maxsize=1)
def get_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint_url,
        aws_access_key_id=settings.minio_access_key,
        aws_secret_access_key=settings.minio_secret_key,
        region_name="us-east-1",
        use_ssl=settings.minio_secure,
        config=BotoConfig(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
