"""SQLAlchemy engine + session factory.

Sync engine by design: the audit hash-chain requires a serialized critical
section (read chain head -> compute row_hash -> insert) that is far easier
to reason about and prove correct synchronously than under async
interleaving. FastAPI runs sync ``def`` path operations in its own
threadpool, so this costs nothing in ergonomics.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: yields a session, commits on success, rolls back on error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Context-manager form for use outside of FastAPI request handling (scripts, tests)."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
