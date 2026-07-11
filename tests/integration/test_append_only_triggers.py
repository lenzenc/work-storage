"""audit_events must reject UPDATE/DELETE/TRUNCATE from a normal connection
-- this is the database-layer half of tamper-evidence (migration 0002)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import audit_repo

pytestmark = pytest.mark.integration


def _seed_one_event(session) -> int:
    event = audit_repo.append_event(
        session,
        event_type="DOCUMENT_CREATED",
        actor="pytest@example.com",
        household_id="HH-TRIGGER-TEST",
        payload={"note": "trigger test seed"},
    )
    session.commit()
    return event.seq


def test_update_is_rejected(db_session):
    seq = _seed_one_event(db_session)
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("UPDATE audit_events SET actor = 'someone-else' WHERE seq = :seq"), {"seq": seq})
    db_session.rollback()


def test_delete_is_rejected(db_session):
    seq = _seed_one_event(db_session)
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("DELETE FROM audit_events WHERE seq = :seq"), {"seq": seq})
    db_session.rollback()


def test_truncate_is_rejected(db_session):
    _seed_one_event(db_session)
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("TRUNCATE audit_events"))
    db_session.rollback()
