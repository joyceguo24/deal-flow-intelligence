"""Creating firms and their users, and the firm's versioned thesis and memo template.

Firm creation is platform operator work (the `app.admin_cli` command), done in a system
session. Everything else here runs in the firm's own tenant session.
"""

import re
import secrets
import uuid
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Firm, MemoTemplate, Thesis, User
from app.schemas.firm_config import (
    DEFAULT_TEMPLATE,
    DEFAULT_THESIS,
    MemoTemplateSpec,
    ThesisCriteria,
)
from app.services.auth import hash_password

_SLUG_CHARS = re.compile(r"[^a-z0-9]+")
MIN_PASSWORD = 12


class FirmConfigError(Exception):
    """A configuration change that cannot be made. The message is shown to the admin."""


def slugify(name: str) -> str:
    slug = _SLUG_CHARS.sub("-", name.lower()).strip("-")[:40].strip("-")
    if len(slug) < 2:
        raise FirmConfigError("The firm name needs at least two letters or digits.")
    return slug


def new_inbound_token() -> str:
    """The part of the firm's intake address that identifies it: deals+<token>@domain.
    Random, so one firm cannot guess another's address."""
    return secrets.token_hex(10)


def create_firm(db: Session, name: str, *, monthly_budget_usd: Decimal = Decimal("500")) -> Firm:
    """A firm with the default thesis and template active (system session)."""
    firm = Firm(
        name=name.strip(),
        slug=slugify(name),
        inbound_token=new_inbound_token(),
        monthly_budget_usd=monthly_budget_usd,
    )
    db.add(firm)
    db.flush()
    db.add(
        Thesis(
            firm_id=firm.id,
            version=1,
            status="active",
            criteria=DEFAULT_THESIS.model_dump(),
        )
    )
    db.add(
        MemoTemplate(
            firm_id=firm.id,
            version=1,
            status="active",
            sections=DEFAULT_TEMPLATE.model_dump()["sections"],
        )
    )
    db.flush()
    return firm


def create_user(
    db: Session, firm_id: uuid.UUID, *, email: str, name: str, role: str, password: str
) -> User:
    if len(password) < MIN_PASSWORD:
        raise FirmConfigError(f"Passwords need at least {MIN_PASSWORD} characters.")
    user = User(
        firm_id=firm_id,
        email=email.strip().lower(),
        name=name.strip(),
        role=role,
        password_hash=hash_password(password),
    )
    db.add(user)
    db.flush()
    return user


# --- versioned configuration -------------------------------------------------------------


def active_thesis(db: Session, firm_id: uuid.UUID) -> Thesis:
    thesis = db.scalar(select(Thesis).where(Thesis.firm_id == firm_id, Thesis.status == "active"))
    if thesis is None:
        raise FirmConfigError("This firm has no active thesis.")
    return thesis


def active_template(db: Session, firm_id: uuid.UUID) -> MemoTemplate:
    template = db.scalar(
        select(MemoTemplate).where(MemoTemplate.firm_id == firm_id, MemoTemplate.status == "active")
    )
    if template is None:
        raise FirmConfigError("This firm has no active memo template.")
    return template


def publish_thesis(
    db: Session, firm_id: uuid.UUID, criteria: ThesisCriteria, user_id: uuid.UUID
) -> Thesis:
    """A new version becomes active; the previous one is retired, never edited, so every
    past run still points at the exact thesis it used."""
    version = (
        db.scalar(select(func.max(Thesis.version)).where(Thesis.firm_id == firm_id)) or 0
    ) + 1
    db.execute(
        update(Thesis)
        .where(Thesis.firm_id == firm_id, Thesis.status == "active")
        .values(status="retired")
    )
    db.flush()
    thesis = Thesis(
        firm_id=firm_id,
        version=version,
        status="active",
        criteria=criteria.model_dump(),
        created_by=user_id,
    )
    db.add(thesis)
    db.flush()
    return thesis


def publish_template(
    db: Session, firm_id: uuid.UUID, spec: MemoTemplateSpec, user_id: uuid.UUID
) -> MemoTemplate:
    version = (
        db.scalar(select(func.max(MemoTemplate.version)).where(MemoTemplate.firm_id == firm_id))
        or 0
    ) + 1
    db.execute(
        update(MemoTemplate)
        .where(MemoTemplate.firm_id == firm_id, MemoTemplate.status == "active")
        .values(status="retired")
    )
    db.flush()
    template = MemoTemplate(
        firm_id=firm_id,
        version=version,
        status="active",
        sections=spec.model_dump()["sections"],
        created_by=user_id,
    )
    db.add(template)
    db.flush()
    return template


def thesis_version(db: Session, firm_id: uuid.UUID, version: int) -> Thesis | None:
    return db.scalar(select(Thesis).where(Thesis.firm_id == firm_id, Thesis.version == version))


def template_version(db: Session, firm_id: uuid.UUID, version: int) -> MemoTemplate | None:
    return db.scalar(
        select(MemoTemplate).where(MemoTemplate.firm_id == firm_id, MemoTemplate.version == version)
    )
