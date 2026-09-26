"""psycopg2 connection pool helpers."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg2
from psycopg2.extensions import connection as PsycopgConnection
from psycopg2.pool import ThreadedConnectionPool


_pool: ThreadedConnectionPool | None = None


def init_pool(database_url: str, minconn: int = 2, maxconn: int = 10) -> None:
    """Initialize the global PostgreSQL connection pool."""

    global _pool
    if _pool is None:
        _pool = ThreadedConnectionPool(minconn=minconn, maxconn=maxconn, dsn=database_url)


def close_pool() -> None:
    """Close all pooled connections."""

    global _pool
    if _pool is not None:
        _pool.closeall()
        _pool = None


@contextmanager
def get_connection() -> Iterator[PsycopgConnection]:
    """Yield a pooled connection and commit or roll back automatically."""

    if _pool is None:
        raise RuntimeError("Database pool is not initialized")
    conn = _pool.getconn()
    conn.autocommit = False
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pool.putconn(conn)
