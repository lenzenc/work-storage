"""Fixtures for integration tests -- require `make up && make migrate` first.

These tests talk to the real Postgres + MinIO containers (not mocks),
because the properties under test -- trigger enforcement, Object Lock
behavior, advisory-lock concurrency -- only exist in the real services.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.engine import SessionLocal, engine
from app.main import app

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="session", autouse=True)
def _require_docker_services():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres not reachable -- run `make up && make migrate` first ({exc})")


@pytest.fixture(scope="session", autouse=True)
def _migrate_schema(_require_docker_services):
    """Make sure the schema is at head once per session (cheap no-op if
    `make migrate` was already run)."""
    alembic_cfg = Config(str(_REPO_ROOT / "alembic.ini"))
    command.upgrade(alembic_cfg, "head")


@pytest.fixture(autouse=True)
def _reset_tables(_migrate_schema):
    """audit_events is append-only by design, and verify_chain deliberately
    walks the ENTIRE table -- so tampering left over from a manual demo
    (`make e2e` / `make tamper`) or an EARLIER TEST in this same run would
    permanently poison every subsequent verify_chain assertion (e.g. a
    tamper test's mutated row would masquerade as "the first bad row" in
    every test that runs after it). Reset before every test, not just once
    per session, so tests are fully order-independent.

    NOTE: this wipes the local dev database's documents/versions/audit
    history (including anything from `make e2e`/the UI) every time the
    integration suite runs. It only ever targets DATABASE_URL, i.e. your
    local docker-compose Postgres.
    """
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_no_truncate"))
        conn.execute(text("TRUNCATE audit_events, document_versions, documents, households CASCADE"))
        conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_no_truncate"))
    yield


@pytest.fixture
def db_session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    finally:
        session.close()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def actor_headers():
    return {"X-Actor-Id": "pytest.integration@example.com"}


@pytest.fixture
def household_id():
    # Unique per test run so tests don't collide with each other's data.
    return f"HH-TEST-{uuid.uuid4().hex[:8]}"


def make_upload_file(name: str = "test.pdf", content: bytes = b"%PDF-1.4 test content"):
    return {"file": (name, content, "application/pdf")}
