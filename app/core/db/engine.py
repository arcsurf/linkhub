"""Creación del engine de SQLAlchemy (SQLite local o PostgreSQL en la nube)."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine, event


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False}, future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        return engine
    # Postgres: pool con verificación previa, apto para varias réplicas.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10, future=True)
