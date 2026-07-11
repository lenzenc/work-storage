-- Demonstrates the second, independent layer of the audit trail's
-- tamper-evidence. The append-only triggers (migration 0002) block a
-- normal application connection from ever running this statement -- so to
-- simulate an attacker (or misconfigured admin) with elevated database
-- privileges, this script explicitly disables the trigger first, exactly
-- as a superuser could in a real deployment.
--
-- The point: even though the trigger can be bypassed by someone with
-- enough privilege, the hash chain computed at write time cannot be
-- transparently patched to match -- GET /audit/verify will report the
-- exact seq where the row was altered. Run `make e2e` before this to
-- populate some events, then `make tamper`, then hit /audit/verify again.

BEGIN;

ALTER TABLE audit_events DISABLE TRIGGER audit_no_update;

UPDATE audit_events
SET payload = jsonb_set(payload, '{filename}', '"TAMPERED-BY-scripts-tamper.sql.pdf"')
WHERE seq = (SELECT MIN(seq) FROM audit_events WHERE event_type = 'VERSION_UPLOADED');

ALTER TABLE audit_events ENABLE TRIGGER audit_no_update;

COMMIT;

\echo 'Tampered with the earliest VERSION_UPLOADED audit row. GET /audit/verify should now report valid=false.'
