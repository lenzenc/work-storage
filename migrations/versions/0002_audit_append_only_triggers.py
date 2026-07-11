"""audit_events append-only enforcement (blocks UPDATE/DELETE/TRUNCATE)

This is the database-layer half of the tamper-evident audit trail: even a
caller with a valid DB connection and no application-layer restriction
cannot alter or remove a row once written. Combined with the hash chain
computed in app/db/audit_repo.py, a bypass of this trigger (e.g. by a
Postgres superuser dropping it) is still detectable via GET /audit/verify,
because the chain would then no longer reconstruct.

Revision ID: 0002_audit_append_only_triggers
Revises: 0001_core_tables
Create Date: 2026-07-10

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_audit_append_only_triggers"
down_revision: Union[str, None] = "0001_core_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_events_block_write() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only: % is not permitted', TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE TRIGGER audit_no_update
        BEFORE UPDATE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION audit_events_block_write();
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_no_delete
        BEFORE DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION audit_events_block_write();
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_no_truncate
        BEFORE TRUNCATE ON audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION audit_events_block_write();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_no_truncate ON audit_events;")
    op.execute("DROP TRIGGER IF EXISTS audit_no_delete ON audit_events;")
    op.execute("DROP TRIGGER IF EXISTS audit_no_update ON audit_events;")
    op.execute("DROP FUNCTION IF EXISTS audit_events_block_write();")
