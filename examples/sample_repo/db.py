"""Database connection helpers for the sample API.

Demo-only: uses sqlite in-memory rather than a real Postgres instance.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

# A single in-process SQLite connection. Real apps would use a connection
# pool and connect to a network database.
_connection: sqlite3.Connection | None = None


def get_connection() -> sqlite3.Connection:
    """Return the shared SQLite connection, initializing it on first use."""
    global _connection
    if _connection is None:
        _connection = sqlite3.connect(":memory:")
        _connection.row_factory = sqlite3.Row
        _init_schema(_connection)
    return _connection


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            action TEXT NOT NULL,
            occurred_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Yield the connection wrapped in a transaction.

    Commits on clean exit, rolls back on exception. This pattern keeps
    callers from forgetting commit/rollback in the happy/error paths.
    """
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def find_user_by_email(email: str) -> dict[str, str] | None:
    """Return the user row matching `email`, or None if not found."""
    conn = get_connection()
    cursor = conn.execute(
        "SELECT id, email, password_hash, password_salt FROM users WHERE email = ?", (email,)
    )
    row = cursor.fetchone()
    return dict(row) if row else None
