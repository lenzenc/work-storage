"""Proves the WORM guarantee actually holds against the real MinIO
service: a locked object's specific version cannot be deleted, and its
retention cannot be shortened, before it expires -- not even via direct
S3 API calls that bypass the application entirely.
"""

from __future__ import annotations

import pytest
from botocore.exceptions import ClientError

from app.config import settings
from app.storage.client import get_s3_client
from tests.integration.conftest import make_upload_file

pytestmark = pytest.mark.integration


def _upload(client, actor_headers, household_id):
    resp = client.post(
        f"/households/{household_id}/documents",
        data={"title": "WORM immutability test", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    assert resp.status_code == 201
    return resp.json()


def test_locked_version_cannot_be_deleted(client, actor_headers, household_id):
    document = _upload(client, actor_headers, household_id)
    object_key = document["versions"][0]["object_key"]

    s3 = get_s3_client()
    head = s3.head_object(Bucket=settings.minio_bucket, Key=object_key)
    version_id = head["VersionId"]

    with pytest.raises(ClientError):
        s3.delete_object(Bucket=settings.minio_bucket, Key=object_key, VersionId=version_id)


def test_locked_version_retention_cannot_be_shortened(client, actor_headers, household_id):
    document = _upload(client, actor_headers, household_id)
    object_key = document["versions"][0]["object_key"]

    s3 = get_s3_client()
    head = s3.head_object(Bucket=settings.minio_bucket, Key=object_key)
    version_id = head["VersionId"]
    current_retain_until = head["ObjectLockRetainUntilDate"]

    from datetime import timedelta

    earlier = current_retain_until - timedelta(days=1)

    with pytest.raises(ClientError):
        s3.put_object_retention(
            Bucket=settings.minio_bucket,
            Key=object_key,
            VersionId=version_id,
            Retention={"Mode": "COMPLIANCE", "RetainUntilDate": earlier},
        )


def test_new_version_does_not_touch_prior_locked_version(client, actor_headers, household_id):
    document = _upload(client, actor_headers, household_id)
    document_id = document["id"]
    v1_key = document["versions"][0]["object_key"]
    v1_etag = document["versions"][0]["object_etag"]

    resp = client.post(
        f"/documents/{document_id}/versions",
        files=make_upload_file(name="v2.pdf", content=b"%PDF-1.4 different content for v2"),
        headers=actor_headers,
    )
    assert resp.status_code == 201

    s3 = get_s3_client()
    head = s3.head_object(Bucket=settings.minio_bucket, Key=v1_key)
    assert head["ETag"].strip('"') == v1_etag, "v1's object must be untouched by a v2 upload"
