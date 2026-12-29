"""Token-based authentication for the sample API.

This is a minimal example used to demo Cascade's code navigation —
not a production-grade auth implementation.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class Session:
    """A user session, identified by an opaque token."""

    user_id: str
    token: str
    expires_at: datetime


# In a real app this would be a database table. Here it's an in-memory
# dictionary for demo simplicity.
_sessions: dict[str, Session] = {}


def _hash_password(password: str, salt: str) -> str:
    """Return a SHA-256 hash of password+salt. Real apps should use bcrypt/argon2."""
    return hashlib.sha256((password + salt).encode("utf-8")).hexdigest()


def login(user_id: str, password: str, expected_hash: str, salt: str) -> Session | None:
    """Validate credentials and create a session if they match.

    Returns the new Session on success, or None if the credentials are
    invalid.
    """
    if _hash_password(password, salt) != expected_hash:
        return None

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
    session = Session(user_id=user_id, token=token, expires_at=expires_at)
    _sessions[token] = session
    return session


def get_session(token: str) -> Session | None:
    """Return the session for `token`, or None if missing/expired."""
    session = _sessions.get(token)
    if session is None:
        return None
    if session.expires_at < datetime.now(timezone.utc):
        _sessions.pop(token, None)
        return None
    return session


def logout(token: str) -> bool:
    """Invalidate `token`. Returns True if a session was removed."""
    return _sessions.pop(token, None) is not None
