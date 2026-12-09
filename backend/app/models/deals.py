"""Companies (shared), deals and their documents (firm-private)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, fk, json_list, uuid_pk

STAGES = ("new", "screening", "diligence", "passed", "invested")
FIT_LABELS = ("prioritize", "consider", "pass")
ORIGINS = ("upload", "email", "api")
DOCUMENT_KINDS = ("deck", "data_room", "call_notes", "other")


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = uuid_pk()
    domain: Mapped[str] = mapped_column(CITEXT, unique=True)
    name: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = created_at()


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    company_id: Mapped[uuid.UUID] = fk("companies.id")
    name: Mapped[str] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text, default="new", server_default=text("'new'"))
    fit_label: Mapped[str | None] = mapped_column(Text)
    fit_reasons: Mapped[list[Any]] = json_list()
    summary: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(Text)
    crm_record_id: Mapped[str | None] = mapped_column(Text)
    flags: Mapped[list[Any]] = json_list()
    created_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    deal_id: Mapped[uuid.UUID] = fk("deals.id", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(Text)
    blob_key: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="received", server_default="received")
    error: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[uuid.UUID | None] = fk(
        "sources.id", ondelete="SET NULL", constraint="documents_source_fk", nullable=True
    )
    page_count: Mapped[int | None] = mapped_column(Integer)
    hidden_text_chars: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    origin: Mapped[str] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = created_at()
