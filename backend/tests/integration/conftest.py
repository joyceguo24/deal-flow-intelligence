"""Database-backed fixtures: a migrated schema, a clean database per test, and factories."""

import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from alembic import command
from app.db import get_engine, get_session_factory, session_scope
from app.models import Base, Firm, User
from app.services.auth import hash_password
from app.services.firms import create_firm
from tests.conftest import TEST_DATABASE_URL

BACKEND_DIR = Path(__file__).resolve().parents[2]
PASSWORD = "correct-horse-battery"
CSRF = {"X-Requested-With": "vci"}
_PASSWORD_HASH = hash_password(PASSWORD)  # hashing is slow on purpose; do it once


@pytest.fixture(scope="session")
def _schema() -> Iterator[None]:
    engine = get_engine()
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    except Exception as exc:  # pragma: no cover - environment problem, not a test failure
        pytest.exit(f"Postgres is not reachable at {TEST_DATABASE_URL}: {exc}", returncode=2)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_db(_schema: None) -> Iterator[None]:
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.tables.values())
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    from app.api.auth import get_login_limiter

    get_login_limiter().reset()


@pytest.fixture
def db(_schema: None) -> Iterator[Session]:
    """A system session (no tenant). Use it to arrange and to inspect, never to act."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def make_firm() -> Callable[..., Firm]:
    def _make(name: str | None = None) -> Firm:
        with session_scope() as session:
            return create_firm(session, name or f"Firm {uuid.uuid4().hex[:6]}")

    return _make


@pytest.fixture
def make_user() -> Callable[..., User]:
    def _make(firm: Firm, role: str = "analyst", email: str | None = None) -> User:
        with session_scope() as session:
            user = User(
                firm_id=firm.id,
                email=email or f"{role}-{uuid.uuid4().hex[:8]}@example.test",
                name=f"Test {role.title()}",
                role=role,
                password_hash=_PASSWORD_HASH,
            )
            session.add(user)
        return user

    return _make


@dataclass
class Member:
    """A signed-in user of one firm, with a test client carrying their session."""

    firm: Firm
    user: User
    client: TestClient


@pytest.fixture
def sign_in() -> Callable[[User, Firm], Member]:
    from app.main import app

    def _sign_in(user: User, firm: Firm) -> Member:
        client = TestClient(app)
        client.headers.update(CSRF)
        response = client.post(
            "/api/v1/auth/login", json={"email": user.email, "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        return Member(firm=firm, user=user, client=client)

    return _sign_in


@pytest.fixture
def member(make_firm, make_user, sign_in) -> Callable[..., Member]:
    """A new firm with one signed-in user of the given role."""

    def _member(role: str = "analyst", firm: Firm | None = None) -> Member:
        firm = firm or make_firm()
        return sign_in(make_user(firm, role), firm)

    return _member


@pytest.fixture
def anon_client() -> TestClient:
    from app.main import app

    client = TestClient(app)
    client.headers.update(CSRF)
    return client
