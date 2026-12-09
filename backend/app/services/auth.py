"""Passwords, server-side sessions and the sign-in rate limit.

These run in a system session: the firm is not known until the user is.
"""

import hashlib
import secrets
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import User, UserSession

_hasher = PasswordHasher()  # argon2id by default
_REFRESH_SLACK = timedelta(minutes=5)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _expiry(created: datetime, now: datetime, settings: Settings) -> datetime:
    """Idle timeout, capped by the absolute lifetime."""
    absolute = created + timedelta(days=settings.session_max_days)
    idle = now + timedelta(hours=settings.session_idle_hours)
    return min(absolute, idle)


def create_session(db: Session, user: User, settings: Settings) -> str:
    """Returns the cookie value. Only its hash is stored."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    db.add(
        UserSession(
            token_hash=hash_token(token),
            user_id=user.id,
            firm_id=user.firm_id,
            created_at=now,
            expires_at=_expiry(now, now, settings),
        )
    )
    return token


def user_for_token(db: Session, token: str, settings: Settings) -> User | None:
    """The active user for a session token, or None. Slides the idle timeout forward."""
    row = db.get(UserSession, hash_token(token))
    now = datetime.now(UTC)
    if row is None:
        return None
    if row.expires_at <= now:
        db.delete(row)
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        return None
    new_expiry = _expiry(row.created_at, now, settings)
    if new_expiry - row.expires_at > _REFRESH_SLACK:
        row.expires_at = new_expiry
        db.commit()
    return user


def end_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))


def end_all_sessions(db: Session, user_id: object) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        # Spend the same time as a real check so the response does not reveal the account.
        verify_password(_DUMMY_HASH, password)
        return None
    # Check the password first, so that timing does not show which accounts are deactivated.
    if not verify_password(user.password_hash, password) or not user.is_active:
        return None
    return user


_DUMMY_HASH = _hasher.hash("not-a-real-password")


class LoginRateLimiter:
    """Limits sign-in attempts per `window` seconds: `limit` for one (email, address) pair,
    and `ip_limit` for one address whatever the email, which stops one client from trying a
    common password against many accounts.

    In-memory, so it is per API process. That is enough for the single-host v1 deployment;
    nginx also limits the request rate (deploy/nginx.conf).
    """

    SWEEP_ABOVE = 10_000  # keys; above this, forget every key with no recent attempt

    def __init__(self, limit: int, ip_limit: int, window_seconds: float = 60.0) -> None:
        self._limit = limit
        self._ip_limit = ip_limit
        self._window = window_seconds
        self._attempts: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: tuple[str, str], now: float) -> deque[float]:
        attempts = self._attempts.get(key) or deque()
        while attempts and now - attempts[0] > self._window:
            attempts.popleft()
        return attempts

    def _sweep(self, now: float) -> None:
        stale = [k for k, v in self._attempts.items() if not v or now - v[-1] > self._window]
        for key in stale:
            del self._attempts[key]

    def allow(self, email: str, ip: str) -> bool:
        pair, address = (email.strip().lower(), ip), ("", ip)
        now = time.monotonic()
        with self._lock:
            if len(self._attempts) > self.SWEEP_ABOVE:
                self._sweep(now)
            by_pair, by_address = self._recent(pair, now), self._recent(address, now)
            if len(by_pair) >= self._limit or len(by_address) >= self._ip_limit:
                return False
            by_pair.append(now)
            by_address.append(now)
            self._attempts[pair], self._attempts[address] = by_pair, by_address
            return True

    def reset(self) -> None:
        with self._lock:
            self._attempts.clear()
