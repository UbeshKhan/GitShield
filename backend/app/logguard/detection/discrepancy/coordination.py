"""Cross-process serialization for pipeline discrepancy writes (CP-16.3).

CP-16.2 persisted the tracker state, but every process still kept its own
in-memory tracker. With more than one application worker, two workers could
read the same history, each advance its own copy, and the later commit would
silently overwrite the other's incident counters (a lost update).

This module gives the CP-15 write unit an exclusive, process-safe transaction:

* **SQLite**: a dedicated engine whose transactions start with
  ``BEGIN IMMEDIATE``. SQLite has one writer, and taking the write lock as the
  *first* statement means a second worker waits (``busy_timeout``) instead of
  reading a snapshot and failing at commit. The read-modify-write is therefore
  atomic across processes.
* **Server databases** (PostgreSQL): a row-level lock on the pipeline's state
  row (``SELECT ... FOR UPDATE``) serializes only the same pipeline.

The caller rehydrates its tracker from the committed state after taking the
lock, so a worker never evaluates a history that another worker has changed.
In-memory SQLite (tests only) has a single connection and needs no extra lock.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.logguard.storage.models import (
    DiscrepancyPipelineStateRow,
    utcnow,
    uuid_hex,
)

#: Dedicated coordination engines, keyed by database URL and lock timeout.
_engines: dict[str, Engine] = {}
_engines_lock = threading.Lock()


def _source_engine(session: Session) -> Engine:
    bind = session.get_bind()
    return bind.engine if isinstance(bind, Connection) else bind


def is_in_memory_sqlite(engine: Engine) -> bool:
    """True for a SQLite database that has no file (single connection)."""
    if engine.dialect.name != "sqlite":
        return False
    return engine.url.database in (None, "", ":memory:")


def _sqlite_on_connect(dbapi_connection, _record) -> None:
    # Let the "begin" event below own the BEGIN statement, so it can be
    # BEGIN IMMEDIATE (write lock from the first statement).
    dbapi_connection.isolation_level = None


def _sqlite_begin_immediate(conn) -> None:
    conn.exec_driver_sql("BEGIN IMMEDIATE")


def coordination_engine(engine: Engine, timeout_seconds: float) -> Engine:
    """Return a dedicated engine whose transactions take the write lock first."""
    key = f"{engine.url}|{timeout_seconds:.3f}"
    with _engines_lock:
        cached = _engines.get(key)
        if cached is not None:
            return cached
        created = create_engine(
            engine.url,
            connect_args={
                "check_same_thread": False,
                "timeout": max(0.0, float(timeout_seconds)),
            },
            poolclass=NullPool,
            future=True,
        )
        event.listen(created, "connect", _sqlite_on_connect)
        event.listen(created, "begin", _sqlite_begin_immediate)
        _engines[key] = created
        return created


def dispose_coordination_engines() -> None:
    """Dispose cached coordination engines (tests / app shutdown)."""
    with _engines_lock:
        engines = list(_engines.values())
        _engines.clear()
    for engine in engines:
        engine.dispose()


@contextmanager
def pipeline_write_transaction(
    session: Session, pipeline_id: UUID
) -> Iterator[Session]:
    """Run a CP-15 read-modify-write unit under a cross-process lock.

    SQLite and in-memory databases: the transaction is committed before the
    block returns. Server databases: the block runs inside a savepoint with the
    pipeline row locked; the caller's outer transaction owns the commit.
    """
    engine = _source_engine(session)
    dialect = engine.dialect.name

    if dialect == "sqlite" and not is_in_memory_sqlite(engine):
        from app.logguard.config import get_settings

        timeout = float(get_settings().discrepancy_state_sync_timeout_seconds)
        db = Session(
            coordination_engine(engine, timeout),
            autoflush=False,
            expire_on_commit=False,
        )
        try:
            db.begin()  # BEGIN IMMEDIATE: waits for the other writer
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
        return

    if is_in_memory_sqlite(engine):
        # One connection, so the caller's session is already exclusive.
        yield session
        return

    # Server database: lock this pipeline's state row for the unit of work.
    key = uuid_hex(pipeline_id)
    manager = session.begin_nested() if session.in_transaction() else session.begin()
    with manager:
        timeout_ms = max(
            1, int(float(_settings_timeout()) * 1000)
        )
        session.execute(text(f"SET LOCAL lock_timeout = {timeout_ms}"))
        session.execute(
            text(
                "INSERT INTO pipeline_discrepancy_state "
                "(pipeline_id, version, updated_at) VALUES (:pipeline_id, 0, :now) "
                "ON CONFLICT (pipeline_id) DO NOTHING"
            ),
            {"pipeline_id": key, "now": utcnow()},
        )
        session.execute(
            select(DiscrepancyPipelineStateRow.pipeline_id)
            .where(DiscrepancyPipelineStateRow.pipeline_id == key)
            .with_for_update()
        )
        yield session


def _settings_timeout() -> float:
    from app.logguard.config import get_settings

    return float(get_settings().discrepancy_state_sync_timeout_seconds)
