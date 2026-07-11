"""The hybrid cross-check: recorded metadata vs. the live WORM object."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.integration.conftest import make_upload_file

pytestmark = pytest.mark.integration


def test_reconcile_passes_for_untouched_version(client, actor_headers, household_id):
    resp = client.post(
        f"/households/{household_id}/documents",
        data={"title": "Reconcile happy path", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    document_id = resp.json()["id"]

    reconcile = client.post(
        f"/documents/{document_id}/versions/1/reconcile", params={"deep": "true"}, headers=actor_headers
    ).json()

    assert reconcile["matches"] is True
    assert reconcile["checks"]["etag_match"] is True
    assert reconcile["checks"]["sha256_match"] is True
    assert reconcile["checks"]["retention_present"] is True
    assert reconcile["checks"]["retain_until_match"] is True


def test_reconcile_detects_metadata_drift(client, actor_headers, household_id, db_session):
    resp = client.post(
        f"/households/{household_id}/documents",
        data={"title": "Reconcile drift", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    document_id = resp.json()["id"]

    # document_versions is NOT protected by an append-only trigger (only
    # audit_events is) -- simulate metadata drift/corruption directly.
    db_session.execute(
        text("UPDATE document_versions SET object_etag = 'deliberately-wrong-etag' WHERE document_id = :doc_id"),
        {"doc_id": document_id},
    )
    db_session.commit()

    reconcile = client.post(
        f"/documents/{document_id}/versions/1/reconcile", headers=actor_headers
    ).json()

    assert reconcile["matches"] is False
    assert reconcile["checks"]["etag_match"] is False
