"""The tamper-evident audit trail: hash-chain writer + verifier.

This is the "Audit-Trail Requirement" half of the hybrid (SEC 17a-4(f)(2)(i)(A)):
a complete, time-stamped record of every create/modify/delete action, with
enough information to reconstruct the original record and every interim
version.

Design
------
Every row's ``row_hash`` covers its own fields *and* the previous row's
``row_hash`` (``prev_hash``), forming a hash chain: altering, deleting, or
reordering any row breaks the chain from that point forward, and
``verify_chain`` detects exactly where. This is enforced two ways at once:

1. **Database layer** -- migration ``0002`` installs triggers that reject
   UPDATE/DELETE/TRUNCATE on ``audit_events`` outright.
2. **Cryptographic layer** -- the hash chain here, which stays valid
   evidence even if #1 were ever bypassed (e.g. by a Postgres superuser
   dropping the trigger) -- ``verify_chain`` would still catch the tamper.

Concurrency
-----------
Two concurrent writers must never read the same chain head and both chain
off it. ``append_event`` takes an *already open* SQLAlchemy ``Session``
(so it can be called in the same transaction as the document/version write
it accompanies -- see ``app/services/documents.py``) and, as its first
action, acquires ``pg_advisory_xact_lock(AUDIT_ADVISORY_LOCK_KEY)``. That
lock is held for the rest of the transaction and auto-released on
commit/rollback, making "read chain head -> compute hash -> insert" a
strict single-writer critical section without taking a table-level lock on
any business table.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings

GENESIS_HASH = "0" * 64

# The fixed, ordered set of fields covered by row_hash. Both the writer
# (append_event) and the verifier (verify_chain) build exactly this shape
# before hashing -- if the shape ever changes, old chains become
# unverifiable, so treat this as a compatibility-sensitive contract.
_HASHED_FIELD_NAMES = (
    "seq",
    "event_type",
    "actor",
    "household_id",
    "document_id",
    "version_id",
    "object_key",
    "object_etag",
    "object_sha256",
    "retain_until",
    "occurred_at",
    "payload",
)


def _to_jsonable(value: Any) -> Any:
    """Recursively normalize a value to something json.dumps can serialize
    deterministically (UUID -> str, datetime -> UTC ISO-8601, dict/list
    walked in place)."""
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        # Naive datetimes are assumed UTC (Postgres timestamptz columns
        # always round-trip as aware datetimes, but be defensive). Always
        # normalize to UTC so the same instant hashes identically
        # regardless of the session's local timezone.
        aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return aware.astimezone(timezone.utc).isoformat()
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v) for v in value]
    return value


def canonical_json(fields: dict[str, Any]) -> str:
    """Deterministic serialization: sorted keys, no whitespace, UTC
    ISO-8601 timestamps, explicit nulls. Must produce byte-identical output
    for byte-identical logical content, on both the writer and verifier
    side.
    """
    normalized = {name: _to_jsonable(fields.get(name)) for name in _HASHED_FIELD_NAMES}
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_row_hash(fields: dict[str, Any], prev_hash: str) -> str:
    payload = canonical_json(fields) + prev_hash
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AppendedEvent:
    seq: int
    id: uuid.UUID
    event_type: str
    actor: str
    household_id: str | None
    document_id: uuid.UUID | None
    version_id: uuid.UUID | None
    object_key: str | None
    object_etag: str | None
    object_sha256: str | None
    retain_until: datetime | None
    occurred_at: datetime
    payload: dict[str, Any]
    prev_hash: str
    row_hash: str


def append_event(
    session: Session,
    *,
    event_type: str,
    actor: str,
    household_id: str | None = None,
    document_id: uuid.UUID | None = None,
    version_id: uuid.UUID | None = None,
    object_key: str | None = None,
    object_etag: str | None = None,
    object_sha256: str | None = None,
    retain_until: datetime | None = None,
    payload: dict[str, Any] | None = None,
) -> AppendedEvent:
    """Append one event to the hash chain. Must be called within an active
    transaction on ``session`` -- callers that also write to
    ``documents``/``document_versions`` should do so in the *same*
    transaction so the WORM write, the metadata write, and the audit entry
    either all land or none do.
    """
    payload = payload or {}

    # Single-writer critical section: held until this transaction commits
    # or rolls back.
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": settings.audit_advisory_lock_key})

    head = session.execute(text("SELECT seq, row_hash FROM audit_events ORDER BY seq DESC LIMIT 1")).first()
    next_seq = (head.seq + 1) if head is not None else 1
    prev_hash = head.row_hash if head is not None else GENESIS_HASH

    occurred_at = session.execute(text("SELECT now()")).scalar_one()
    event_id = uuid.uuid4()

    fields = {
        "seq": next_seq,
        "event_type": event_type,
        "actor": actor,
        "household_id": household_id,
        "document_id": document_id,
        "version_id": version_id,
        "object_key": object_key,
        "object_etag": object_etag,
        "object_sha256": object_sha256,
        "retain_until": retain_until,
        "occurred_at": occurred_at,
        "payload": payload,
    }
    row_hash = compute_row_hash(fields, prev_hash)

    session.execute(
        text(
            """
            INSERT INTO audit_events
                (seq, id, event_type, actor, household_id, document_id, version_id,
                 object_key, object_etag, object_sha256, retain_until, occurred_at,
                 payload, prev_hash, row_hash)
            VALUES
                (:seq, :id, :event_type, :actor, :household_id, :document_id, :version_id,
                 :object_key, :object_etag, :object_sha256, :retain_until, :occurred_at,
                 CAST(:payload AS JSONB), :prev_hash, :row_hash)
            """
        ),
        {
            "seq": next_seq,
            "id": event_id,
            "event_type": event_type,
            "actor": actor,
            "household_id": household_id,
            "document_id": document_id,
            "version_id": version_id,
            "object_key": object_key,
            "object_etag": object_etag,
            "object_sha256": object_sha256,
            "retain_until": retain_until,
            "occurred_at": occurred_at,
            "payload": json.dumps(_to_jsonable(payload)),
            "prev_hash": prev_hash,
            "row_hash": row_hash,
        },
    )

    return AppendedEvent(
        seq=next_seq,
        id=event_id,
        event_type=event_type,
        actor=actor,
        household_id=household_id,
        document_id=document_id,
        version_id=version_id,
        object_key=object_key,
        object_etag=object_etag,
        object_sha256=object_sha256,
        retain_until=retain_until,
        occurred_at=occurred_at,
        payload=payload,
        prev_hash=prev_hash,
        row_hash=row_hash,
    )


@dataclass(frozen=True)
class VerifyResult:
    valid: bool
    events_checked: int
    first_bad_seq: int | None = None
    reason: str | None = None


def verify_chain(session: Session) -> VerifyResult:
    """Re-walk the entire chain from genesis and prove (or disprove) that
    no row has been altered, deleted, inserted out of order, or reordered.

    Three independent things are checked per row, any of which can catch a
    tamper that bypassed the append-only triggers:
      1. ``seq`` is contiguous (a gap means a row was deleted).
      2. ``prev_hash`` equals the previous row's ``row_hash`` (a mismatch
         means a row was inserted/reordered/removed between them).
      3. The stored ``row_hash`` matches one recomputed from the row's own
         fields (a mismatch means the row's content was altered in place).
    """
    rows = session.execute(
        text(
            """
            SELECT seq, event_type, actor, household_id, document_id, version_id,
                   object_key, object_etag, object_sha256, retain_until, occurred_at,
                   payload, prev_hash, row_hash
            FROM audit_events
            ORDER BY seq ASC
            """
        )
    ).mappings().all()

    expected_prev = GENESIS_HASH
    expected_seq: int | None = None
    checked = 0

    for row in rows:
        if expected_seq is not None and row["seq"] != expected_seq + 1:
            return VerifyResult(
                valid=False,
                events_checked=checked,
                first_bad_seq=row["seq"],
                reason=(
                    f"sequence gap: expected seq {expected_seq + 1}, found {row['seq']} "
                    "(a row was likely deleted)"
                ),
            )

        if row["prev_hash"] != expected_prev:
            return VerifyResult(
                valid=False,
                events_checked=checked,
                first_bad_seq=row["seq"],
                reason="prev_hash does not match the preceding row's row_hash (row inserted, reordered, or removed)",
            )

        fields = {name: row[name] for name in _HASHED_FIELD_NAMES}
        recomputed = compute_row_hash(fields, row["prev_hash"])
        if recomputed != row["row_hash"]:
            return VerifyResult(
                valid=False,
                events_checked=checked,
                first_bad_seq=row["seq"],
                reason="row_hash does not match recomputed hash (row content was altered)",
            )

        expected_prev = row["row_hash"]
        expected_seq = row["seq"]
        checked += 1

    return VerifyResult(valid=True, events_checked=checked)
