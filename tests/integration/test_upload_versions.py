"""Version-aware document model: uploads never overwrite a prior version."""

from __future__ import annotations

import pytest

from tests.integration.conftest import make_upload_file

pytestmark = pytest.mark.integration


def test_first_upload_creates_version_1(client, actor_headers, household_id):
    resp = client.post(
        f"/households/{household_id}/documents",
        data={"title": "Statement", "doc_type": "statement"},
        files=make_upload_file(content=b"%PDF v1 content"),
        headers=actor_headers,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["current_version_no"] == 1
    assert body["version_count"] == 1
    assert len(body["versions"]) == 1
    assert body["versions"][0]["version_no"] == 1


def test_second_upload_creates_distinct_version_and_key(client, actor_headers, household_id):
    resp1 = client.post(
        f"/households/{household_id}/documents",
        data={"title": "Statement", "doc_type": "statement"},
        files=make_upload_file(content=b"%PDF v1 content"),
        headers=actor_headers,
    )
    document_id = resp1.json()["id"]
    v1_key = resp1.json()["versions"][0]["object_key"]
    v1_sha = resp1.json()["versions"][0]["sha256"]

    resp2 = client.post(
        f"/documents/{document_id}/versions",
        files=make_upload_file(name="v2.pdf", content=b"%PDF v2 corrected content"),
        headers=actor_headers,
    )
    assert resp2.status_code == 201
    v2 = resp2.json()
    assert v2["version_no"] == 2
    assert v2["object_key"] != v1_key
    assert v2["sha256"] != v1_sha

    detail = client.get(f"/documents/{document_id}", headers=actor_headers).json()
    assert detail["current_version_no"] == 2
    assert detail["version_count"] == 2
    version_nos = sorted(v["version_no"] for v in detail["versions"])
    assert version_nos == [1, 2]


def test_prior_version_remains_independently_downloadable(client, actor_headers, household_id):
    resp1 = client.post(
        f"/households/{household_id}/documents",
        data={"title": "Statement", "doc_type": "statement"},
        files=make_upload_file(content=b"%PDF v1 original bytes"),
        headers=actor_headers,
    )
    document_id = resp1.json()["id"]

    client.post(
        f"/documents/{document_id}/versions",
        files=make_upload_file(name="v2.pdf", content=b"%PDF v2 different bytes"),
        headers=actor_headers,
    )

    v1_download = client.get(f"/documents/{document_id}/versions/1/content", headers=actor_headers)
    assert v1_download.status_code == 200
    assert v1_download.content == b"%PDF v1 original bytes"

    v2_download = client.get(f"/documents/{document_id}/versions/2/content", headers=actor_headers)
    assert v2_download.status_code == 200
    assert v2_download.content == b"%PDF v2 different bytes"


def test_missing_actor_header_is_rejected(client, household_id):
    resp = client.post(
        f"/households/{household_id}/documents",
        data={"title": "No actor", "doc_type": "test"},
        files=make_upload_file(),
    )
    assert resp.status_code == 400
