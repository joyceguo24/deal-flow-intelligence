"""Shared FastAPI dependencies: who is calling, their firm's database session, and loaders.

The firm always comes from the caller's session, never from the request. Every firm route
gets a `TenantDb`, a session confined to that firm by row-level security, so a resource of
another firm is simply not found (404), whatever id the request names.
"""

import ipaddress
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Path, Request
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db, tenant_factory
from app.errors import ApiError, forbidden, not_found
from app.models import Claim, Conversation, Deal, Document, Run, Source, User
from app.services import auth

SESSION_COOKIE = "sid"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "vci"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
ROLE_RANK = {"analyst": 1, "associate": 2, "partner": 3, "admin": 4}

SystemDb = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def csrf_guard(request: Request) -> None:
    """Every state-changing browser request carries a custom header. Webhooks are signed
    instead, and their routes are mounted without this guard."""
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        raise forbidden("Missing or wrong X-Requested-With header.")


def client_ip(request: Request) -> str | None:
    host = request.client.host if request.client else None
    if host is None:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


@dataclass(frozen=True)
class Principal:
    """The signed-in user. `firm_id` scopes everything the request may touch."""

    user_id: uuid.UUID
    firm_id: uuid.UUID
    role: str
    email: str
    name: str
    ip: str | None

    def at_least(self, role: str) -> bool:
        return ROLE_RANK.get(self.role, 0) >= ROLE_RANK[role]


def get_principal(request: Request, db: SystemDb, settings: AppSettings) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    user: User | None = auth.user_for_token(db, token, settings) if token else None
    if user is None:
        raise ApiError(401, "Sign in to continue.")
    return Principal(
        user_id=user.id,
        firm_id=user.firm_id,
        role=user.role,
        email=user.email,
        name=user.name,
        ip=client_ip(request),
    )


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def get_tenant_db(principal: CurrentPrincipal) -> Iterator[Session]:
    session = tenant_factory(principal.firm_id)()
    try:
        yield session
    finally:
        session.close()


TenantDb = Annotated[Session, Depends(get_tenant_db)]


def _require(role: str):
    def dep(principal: CurrentPrincipal) -> Principal:
        if not principal.at_least(role):
            raise forbidden(f"This needs the {role} role or higher.")
        return principal

    return dep


AdminPrincipal = Annotated[Principal, Depends(_require("admin"))]


# --- loaders: the row, if this firm can see it -------------------------------------------


def _loader(model: type, param: str, what: str):
    def dep(db: TenantDb, entity_id: Annotated[uuid.UUID, Path(alias=param)]):
        row = db.get(model, entity_id)
        if row is None:
            raise not_found(what)
        return row

    return dep


DealDep = Annotated[Deal, Depends(_loader(Deal, "deal_id", "Deal"))]
RunDep = Annotated[Run, Depends(_loader(Run, "run_id", "Run"))]
DocumentDep = Annotated[Document, Depends(_loader(Document, "document_id", "Document"))]
SourceDep = Annotated[Source, Depends(_loader(Source, "source_id", "Source"))]
ClaimDep = Annotated[Claim, Depends(_loader(Claim, "claim_id", "Claim"))]


def _conversation(
    db: TenantDb,
    principal: CurrentPrincipal,
    conversation_id: Annotated[uuid.UUID, Path()],
) -> Conversation:
    """Conversations are private to the user who started them, within the firm."""
    row = db.get(Conversation, conversation_id)
    if row is None or row.user_id != principal.user_id:
        raise not_found("Conversation")
    return row


ConversationDep = Annotated[Conversation, Depends(_conversation)]
