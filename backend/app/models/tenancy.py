"""Firms (tenants), users, sessions, and each firm's versioned thesis and memo template."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, Numeric, Text, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, fk, json_dict, uuid_pk

ROLES = ("analyst", "associate", "partner", "admin")
CONFIG_STATUSES = ("draft", "active", "retired")


class Firm(Base):
    __tablename__ = "firms"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    inbound_token: Mapped[str] = mapped_column(Text, unique=True)
    monthly_budget_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("500"), server_default=text("500")
    )
    auto_deep_on_prioritize: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    retention_days: Mapped[int | None] = mapped_column(Integer)
    crm: Mapped[dict[str, Any]] = json_dict()
    created_at: Mapped[datetime] = created_at()


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = created_at()


class UserSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID] = fk("users.id", ondelete="CASCADE")
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    created_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Thesis(Base):
    __tablename__ = "theses"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    criteria: Mapped[dict[str, Any]] = mapped_column()
    created_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = created_at()


class MemoTemplate(Base):
    __tablename__ = "memo_templates"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    sections: Mapped[list[Any]] = mapped_column()
    created_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = created_at()
