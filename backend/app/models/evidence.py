"""Sources, their searchable chunks, recorded facts, and memo claims with citations."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Computed, DateTime, Integer, SmallInteger, Text, text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, fk, json_list, uuid_pk

SOURCE_KINDS = ("document", "web", "provider", "crm_note")
CLAIM_TYPES = (
    "financial",
    "traction",
    "team",
    "market",
    "product",
    "competition",
    "legal",
    "other",
)
CLAIM_STATUSES = ("corroborated", "single_source", "founder_reported", "conflicting", "unverified")
STANCES = ("supports", "contradicts")
FEEDBACK_VERDICTS = ("correct", "incorrect", "unsupported", "missing_context")

# Trust ranks: lower is more trusted. Recency breaks ties.
TRUST_FIRM_DATA = 1  # the firm's own data room and CRM notes
TRUST_LICENSED = 2  # licensed data providers
TRUST_FOUNDER = 3  # the founder's deck and other founder material
TRUST_NEWS = 4
TRUST_WEB = 5


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID | None] = fk("firms.id", ondelete="CASCADE", nullable=True)
    deal_id: Mapped[uuid.UUID | None] = fk("deals.id", ondelete="CASCADE", nullable=True)
    company_id: Mapped[uuid.UUID | None] = fk("companies.id", nullable=True)
    kind: Mapped[str] = mapped_column(Text)
    license_scope: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(Text)
    trust_rank: Mapped[int] = mapped_column(SmallInteger)
    founder_material: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(Text)
    page_starts: Mapped[list[Any]] = json_list()
    retrieved_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()

    @property
    def is_public(self) -> bool:
        return self.firm_id is None


class SourceChunk(Base):
    __tablename__ = "source_chunks"

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = fk("sources.id", ondelete="CASCADE")
    firm_id: Mapped[uuid.UUID | None] = fk("firms.id", ondelete="CASCADE", nullable=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )


class Fact(Base):
    __tablename__ = "facts"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID | None] = fk("firms.id", ondelete="CASCADE", nullable=True)
    deal_id: Mapped[uuid.UUID | None] = fk("deals.id", ondelete="CASCADE", nullable=True)
    company_id: Mapped[uuid.UUID] = fk("companies.id")
    source_id: Mapped[uuid.UUID] = fk("sources.id", ondelete="CASCADE")
    field: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Memo(Base):
    __tablename__ = "memos"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    deal_id: Mapped[uuid.UUID] = fk("deals.id", ondelete="CASCADE")
    run_id: Mapped[uuid.UUID] = fk("runs.id", ondelete="CASCADE", unique=True)
    kind: Mapped[str] = mapped_column(Text)
    template_version: Mapped[int | None] = mapped_column(Integer)
    thesis_version: Mapped[int | None] = mapped_column(Integer)
    fit_label: Mapped[str | None] = mapped_column(Text)
    sections: Mapped[list[Any]] = json_list()
    fit_reasons: Mapped[list[Any]] = json_list()
    founder_questions: Mapped[list[Any]] = json_list()
    dropped_claims: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = created_at()


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    memo_id: Mapped[uuid.UUID] = fk("memos.id", ondelete="CASCADE")
    section_key: Mapped[str] = mapped_column(Text)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    normalized_value: Mapped[str | None] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    high_stakes: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reviewer_verdict: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class Citation(Base):
    __tablename__ = "citations"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    claim_id: Mapped[uuid.UUID] = fk("claims.id", ondelete="CASCADE")
    source_id: Mapped[uuid.UUID] = fk("sources.id", ondelete="CASCADE")
    stance: Mapped[str] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer)
    repaired: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    claim_id: Mapped[uuid.UUID] = fk("claims.id", ondelete="CASCADE")
    user_id: Mapped[uuid.UUID] = fk("users.id")
    verdict: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
