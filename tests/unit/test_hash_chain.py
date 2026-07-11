"""Unit tests for the hash-chain primitives -- no docker services required."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.db.audit_repo import GENESIS_HASH, canonical_json, compute_row_hash


def _fields(**overrides):
    base = {
        "seq": 1,
        "event_type": "DOCUMENT_CREATED",
        "actor": "amy.client@example.com",
        "household_id": "HH-1001",
        "document_id": uuid.UUID("11111111-1111-1111-1111-111111111111"),
        "version_id": uuid.UUID("22222222-2222-2222-2222-222222222222"),
        "object_key": "HH-1001/doc/v1/abc-file.pdf",
        "object_etag": "etag123",
        "object_sha256": "a" * 64,
        "retain_until": datetime(2032, 1, 1, tzinfo=timezone.utc),
        "occurred_at": datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone.utc),
        "payload": {"filename": "file.pdf", "size_bytes": 1234},
    }
    base.update(overrides)
    return base


def test_genesis_hash_is_64_hex_chars():
    assert len(GENESIS_HASH) == 64
    assert GENESIS_HASH == "0" * 64
    int(GENESIS_HASH, 16)  # does not raise


def test_canonical_json_is_deterministic_regardless_of_payload_key_order():
    a = _fields(payload={"b": 2, "a": 1})
    b = _fields(payload={"a": 1, "b": 2})
    assert canonical_json(a) == canonical_json(b)


def test_canonical_json_has_no_whitespace():
    out = canonical_json(_fields())
    assert " " not in out
    assert "\n" not in out


def test_row_hash_is_deterministic_for_identical_input():
    fields = _fields()
    h1 = compute_row_hash(fields, GENESIS_HASH)
    h2 = compute_row_hash(fields, GENESIS_HASH)
    assert h1 == h2
    assert len(h1) == 64


def test_row_hash_changes_if_any_field_changes():
    base = compute_row_hash(_fields(), GENESIS_HASH)
    for override in [
        {"actor": "someone.else@example.com"},
        {"object_sha256": "b" * 64},
        {"payload": {"filename": "different.pdf", "size_bytes": 1234}},
        {"event_type": "VERSION_UPLOADED"},
    ]:
        mutated = compute_row_hash(_fields(**override), GENESIS_HASH)
        assert mutated != base, f"hash did not change for override {override}"


def test_row_hash_changes_if_prev_hash_changes():
    fields = _fields()
    h1 = compute_row_hash(fields, GENESIS_HASH)
    h2 = compute_row_hash(fields, "f" * 64)
    assert h1 != h2


def test_row_hash_treats_naive_and_utc_aware_datetimes_as_equivalent():
    """occurred_at coming back from Postgres is always tz-aware, but be
    defensive: a naive datetime should be treated as UTC, not as some
    other implicit timezone."""
    naive = datetime(2026, 7, 10, 12, 0, 0)
    aware_utc = datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone.utc)
    h1 = compute_row_hash(_fields(occurred_at=naive), GENESIS_HASH)
    h2 = compute_row_hash(_fields(occurred_at=aware_utc), GENESIS_HASH)
    assert h1 == h2


def test_row_hash_distinguishes_different_instants_in_different_timezones():
    # Same wall-clock time, different offsets -> different instants -> different hash.
    t1 = datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone(timedelta(hours=5)))
    h1 = compute_row_hash(_fields(occurred_at=t1), GENESIS_HASH)
    h2 = compute_row_hash(_fields(occurred_at=t2), GENESIS_HASH)
    assert h1 != h2
