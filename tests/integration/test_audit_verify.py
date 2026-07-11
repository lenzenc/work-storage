"""GET-/audit/verify-equivalent chain verification -- the cryptographic
half of tamper-evidence. These tests deliberately bypass the append-only
triggers (as a privileged actor could) to prove the hash chain still
catches what the triggers alone would miss.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db import audit_repo

pytestmark = pytest.mark.integration


def _seed(session, n: int, household_id: str) -> list[int]:
    seqs = []
    for i in range(n):
        event = audit_repo.append_event(
            session,
            event_type="VERSION_UPLOADED",
            actor="pytest@example.com",
            household_id=household_id,
            payload={"i": i},
        )
        seqs.append(event.seq)
    session.commit()
    return seqs


def test_verify_reports_valid_on_untouched_chain(db_session, household_id):
    _seed(db_session, 3, household_id)
    result = audit_repo.verify_chain(db_session)
    assert result.valid is True
    assert result.first_bad_seq is None


def test_verify_detects_in_place_row_tampering(db_session, household_id):
    seqs = _seed(db_session, 3, household_id)
    target_seq = seqs[0]

    # Simulate a privileged actor bypassing the append-only trigger.
    db_session.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_no_update"))
    db_session.execute(
        text("UPDATE audit_events SET payload = '{\"i\": \"TAMPERED\"}'::jsonb WHERE seq = :seq"),
        {"seq": target_seq},
    )
    db_session.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_no_update"))
    db_session.commit()

    result = audit_repo.verify_chain(db_session)
    assert result.valid is False
    assert result.first_bad_seq == target_seq
    assert "row_hash" in result.reason


def test_verify_detects_row_deletion_as_a_sequence_gap(db_session, household_id):
    seqs = _seed(db_session, 3, household_id)
    middle_seq = seqs[1]

    db_session.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_no_delete"))
    db_session.execute(text("DELETE FROM audit_events WHERE seq = :seq"), {"seq": middle_seq})
    db_session.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_no_delete"))
    db_session.commit()

    result = audit_repo.verify_chain(db_session)
    assert result.valid is False
    assert result.first_bad_seq == seqs[2]
    assert "gap" in result.reason
