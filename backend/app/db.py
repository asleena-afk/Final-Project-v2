import threading

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app import config

_pool: ConnectionPool | None = None
_lock = threading.Lock()


def _get_pool() -> ConnectionPool:
    """Created on first use. Opening a new Postgres connection per request cost about a second each time
    (TLS to the Supabase pooler); a small pool of warm connections makes it near zero."""
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                _pool = ConnectionPool(
                    config.DATABASE_URL,
                    min_size=1,
                    max_size=5,  # the free Supabase session pooler allows few clients, and one app instance is enough
                    max_idle=300,
                    max_lifetime=1800,
                    check=ConnectionPool.check_connection,  # drop connections the pooler closed while the app was idle
                    kwargs={"row_factory": dict_row, "prepare_threshold": None},
                    open=True,
                )
    return _pool


def get_db():
    """One connection per request; commits on success, rolls back on error.

    SET LOCAL lasts for this request's transaction only, so it also works behind the Supabase pooler.
    """
    with _get_pool().connection() as conn:
        # One round trip, not two: the database is far away, so every statement costs real time.
        conn.execute(f"set local timezone to '{config.TIMEZONE}'; set local search_path to tt2, public")
        yield conn
