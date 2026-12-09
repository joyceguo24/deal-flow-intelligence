"""Engine, sessions and the tenant boundary.

Two kinds of session:
- a *tenant* session (`tenant_session(firm_id)`, or a request's `TenantDb`): every
  transaction switches to the role vci_tenant and sets app.firm_id, so Postgres row-level
  security limits every statement to that firm's rows plus shared public rows;
- a *system* session (`get_session_factory()()`): no role switch. Used only for work that
  is not about one firm: sign-in lookups, claiming jobs, migrations, evals setup.

The settings are applied with SET LOCAL, so they end with the transaction and a pooled
connection never carries one firm's setting into another firm's request.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.config import get_settings

SessionFactory = Callable[[], Session]
TENANT_ROLE = "vci_tenant"
FIRM_KEY = "firm_id"


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _enter_tenant(session: Session, _: SessionTransaction, connection: Connection) -> None:
    firm_id = session.info.get(FIRM_KEY)
    if firm_id is None:
        return
    connection.exec_driver_sql(f"SET LOCAL ROLE {TENANT_ROLE}")
    connection.execute(
        text("SELECT set_config('app.firm_id', :firm, true)"), {"firm": str(firm_id)}
    )


def tenant_factory(firm_id: uuid.UUID, base: SessionFactory | None = None) -> SessionFactory:
    """A session factory whose sessions are confined to one firm."""
    make = base or get_session_factory()

    def factory() -> Session:
        session = make()
        session.info[FIRM_KEY] = firm_id
        return session

    return factory


def firm_of(session: Session) -> uuid.UUID | None:
    value: Any = session.info.get(FIRM_KEY)
    return value if isinstance(value, uuid.UUID) else None


def get_db() -> Iterator[Session]:
    """FastAPI dependency: a system session, for routes that are not about one firm."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def session_scope(factory: SessionFactory | None = None) -> Iterator[Session]:
    """A transaction: commit on success, roll back on error."""
    session = (factory or get_session_factory())()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def tenant_session(firm_id: uuid.UUID, base: SessionFactory | None = None) -> Iterator[Session]:
    """A committed transaction confined to one firm."""
    with session_scope(tenant_factory(firm_id, base)) as session:
        yield session
