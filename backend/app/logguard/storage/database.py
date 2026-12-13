"""Database engine/session management (Person 1).

SQLite is the MVP store (blueprint §3). `DATABASE_URL` comes from settings;
Alembic (matrix A2) owns schema migrations — `init_db` is only a dev
convenience for a fresh checkout and is a no-op when the DB already exists.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.logguard.config import get_settings
from app.logguard.storage.models import Base


def normalize_database_url(url: str) -> str:
    """Use the installed psycopg 3 driver for PostgreSQL URLs.

    Supabase and most hosts provide ``postgresql://`` URLs, which SQLAlchemy
    maps to psycopg2. GitShield installs psycopg 3, so make the driver explicit.
    """
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def make_engine(url: str | None = None) -> Engine:
    resolved = normalize_database_url(url or get_settings().database_url)
    connect_args = {"check_same_thread": False} if resolved.startswith("sqlite") else {}
    return create_engine(resolved, connect_args=connect_args, future=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create tables if missing (dev convenience; Alembic is authoritative)."""
    Base.metadata.create_all(bind=engine)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# -- GitShield integration: module-level default engine/factory ---------------
# When LogGuard is embedded in the GitShield app, the host wires
# ``app.state.session_factory`` explicitly. When it is not (e.g. tests that
# build their own engine and assign it to app.state), the fallback below
# builds a lazily-initialized default from settings. Thread-safe.
_default_engine: Engine | None = None
_default_factory: sessionmaker[Session] | None = None
_default_lock = threading.Lock()


def get_default_engine() -> Engine:
    global _default_engine
    if _default_engine is None:
        with _default_lock:
            if _default_engine is None:
                _default_engine = make_engine()
    return _default_engine


def get_default_session_factory() -> sessionmaker[Session]:
    global _default_factory
    if _default_factory is None:
        with _default_lock:
            if _default_factory is None:
                _default_factory = make_session_factory(get_default_engine())
    return _default_factory


def reset_default_engine() -> None:
    """Reset the cached default engine/factory (tests only)."""
    global _default_engine, _default_factory
    with _default_lock:
        _default_engine = None
        _default_factory = None
