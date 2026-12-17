"""PostgreSQL storage for a shared writing study."""

import atexit
from contextlib import contextmanager
from functools import lru_cache
from threading import Lock

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from storage import SCHEMA, Storage, StorageError, _day_start


_startup_lock = Lock()


class _Queries:
    """Adapt the shared SQL placeholders without formatting any values."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, params=()):
        return self.conn.execute(query.replace("?", "%s"), params)


class PostgresStorage(Storage):
    _study = True
    _write_lock = " FOR UPDATE"

    def __init__(self, database_url):
        try:
            if not database_url.startswith(("postgresql://", "postgres://")):
                raise ValueError
            options = conninfo_to_dict(database_url)
            host = options.get("host")
            if not host:
                raise ValueError
            if host not in {"localhost", "127.0.0.1", "::1"}:
                if options.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
                    raise ValueError
            self.pool = ConnectionPool(
                database_url,
                kwargs={"row_factory": dict_row, "connect_timeout": 8, "prepare_threshold": None},
                min_size=0, max_size=5, timeout=12, max_idle=90,
                check=ConnectionPool.check_connection,
                open=True,
            )
        except (ValueError, psycopg.Error):
            raise StorageError("Check the PostgreSQL connection settings.") from None

        try:
            with self._connection(write=True) as db:
                # Two app processes may start at the same time.
                db.execute("SELECT pg_advisory_xact_lock(426308531)")
                db.execute("CREATE SCHEMA IF NOT EXISTS story_study")
                new_limits = db.execute(
                    "SELECT to_regclass('story_study.hint_api_requests') IS NULL AS needed"
                ).fetchone()["needed"]
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        db.execute(statement)
                if new_limits:
                    # Previously, only successful hints had timestamps.
                    now = self._request_time(db)
                    db.execute("""
                        INSERT INTO hint_api_requests (session_id, requested_at)
                        SELECT session_id, EXTRACT(EPOCH FROM shown_at::timestamptz)
                        FROM hints
                        WHERE generation_source = 'live' AND shown_at::timestamptz >= to_timestamp(?)
                    """, (min(_day_start(now), now - 60),))
                # Remove only the previous checkbox rule. Keep all old records.
                old_check = db.execute("""
                    SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'story_study.sessions'::regclass
                      AND contype = 'c' AND conname = 'sessions_check'
                      AND pg_get_constraintdef(oid) =
                          'CHECK (((is_demo = 1) OR ((consented_at IS NOT NULL) AND (consent_version IS NOT NULL))))'
                """).fetchone()
                if old_check:
                    db.execute("ALTER TABLE story_study.sessions DROP CONSTRAINT sessions_check")
        except Exception:
            self.pool.close()
            raise

    def _request_time(self, conn):
        # All workers share this lock. Read the database clock after waiting.
        conn.execute("SELECT pg_advisory_xact_lock(426308532)")
        return conn.execute(
            "SELECT EXTRACT(EPOCH FROM clock_timestamp())::double precision AS seconds"
        ).fetchone()["seconds"]

    @contextmanager
    def _connection(self, write=False):
        try:
            with self.pool.connection() as conn, conn.transaction():
                if write:
                    # Counts must see requests committed while we waited for the lock.
                    conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                else:
                    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                # SET LOCAL also works with a transaction pooler.
                conn.execute("SET LOCAL search_path TO story_study")
                conn.execute("SET LOCAL statement_timeout = '15s'")
                yield _Queries(conn)
        except psycopg.Error:
            # Driver messages may include credentials or submitted text.
            raise StorageError("We could not reach the study database. Please try again.") from None


@lru_cache(maxsize=1)
def _shared_store(database_url):
    store = PostgresStorage(database_url)
    atexit.register(store.pool.close)
    return store


def study_store(database_url):
    """Create one pool even if several writers open the app together."""
    with _startup_lock:
        return _shared_store(database_url)
