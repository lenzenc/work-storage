"""household_id is the key identifier every document is scoped by -- one
household must never see another's documents."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.conftest import make_upload_file

pytestmark = pytest.mark.integration


def test_household_listing_is_isolated(client, actor_headers):
    household_a = f"HH-TEST-A-{uuid.uuid4().hex[:8]}"
    household_b = f"HH-TEST-B-{uuid.uuid4().hex[:8]}"

    resp_a = client.post(
        f"/households/{household_a}/documents",
        data={"title": "Household A doc", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    assert resp_a.status_code == 201

    resp_b = client.post(
        f"/households/{household_b}/documents",
        data={"title": "Household B doc", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    assert resp_b.status_code == 201

    docs_a = client.get(f"/households/{household_a}/documents", headers=actor_headers).json()
    docs_b = client.get(f"/households/{household_b}/documents", headers=actor_headers).json()

    assert [d["title"] for d in docs_a] == ["Household A doc"]
    assert [d["title"] for d in docs_b] == ["Household B doc"]
    assert resp_a.json()["id"] not in [d["id"] for d in docs_b]
    assert resp_b.json()["id"] not in [d["id"] for d in docs_a]


def test_household_id_must_match_safe_pattern(client, actor_headers):
    resp = client.post(
        "/households/not a valid id!/documents",
        data={"title": "x", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    assert resp.status_code == 422


def test_audit_events_filterable_by_household(client, actor_headers):
    household_a = f"HH-TEST-A-{uuid.uuid4().hex[:8]}"
    household_b = f"HH-TEST-B-{uuid.uuid4().hex[:8]}"

    client.post(
        f"/households/{household_a}/documents",
        data={"title": "A", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )
    client.post(
        f"/households/{household_b}/documents",
        data={"title": "B", "doc_type": "test"},
        files=make_upload_file(),
        headers=actor_headers,
    )

    events_a = client.get("/audit/events", params={"household_id": household_a}, headers=actor_headers).json()
    assert all(e["household_id"] == household_a for e in events_a)
    assert len(events_a) >= 1
