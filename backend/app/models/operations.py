"""Runs and their steps, chat, intake bookkeeping, jobs, model-call log, audit and evals."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, fk, json_dict, json_list, uuid_pk

TIERS = ("triage", "deep")
ACTIVE_RUN_STATUSES = ("queued", "running", "waiting_budget")
FINAL_RUN_STATUSES = ("succeeded", "failed", "cancelled")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    deal_id: Mapped[uuid.UUID] = fk("deals.id", ondelete="CASCADE")
    tier: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued")
    step: Mapped[str | None] = mapped_column(Text)
    thesis_version: Mapped[int | None] = mapped_column(Integer)
    template_version: Mapped[int | None] = mapped_column(Integer)
    config: Mapped[dict[str, Any]] = json_dict()
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 5), default=Decimal(0), server_default="0"
    )
    error: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = created_at()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunStep(Base):
    __tablename__ = "run_steps"

    run_id: Mapped[uuid.UUID] = fk("runs.id", ondelete="CASCADE", primary_key=True)
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    step: Mapped[str] = mapped_column(Text, primary_key=True)
    ordinal: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    output: Mapped[dict[str, Any] | None] = mapped_column()
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    deal_id: Mapped[uuid.UUID] = fk("deals.id", ondelete="CASCADE")
    user_id: Mapped[uuid.UUID] = fk("users.id")
    title: Mapped[str] = mapped_column(Text, default="New conversation")
    created_at: Mapped[datetime] = created_at()


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    conversation_id: Mapped[uuid.UUID] = fk("conversations.id", ondelete="CASCADE")
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[Any]] = json_list()
    status: Mapped[str] = mapped_column(Text, default="complete", server_default="complete")
    created_at: Mapped[datetime] = created_at()


class InboundMessage(Base):
    __tablename__ = "inbound_messages"

    id: Mapped[uuid.UUID] = uuid_pk()
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    message_id: Mapped[str] = mapped_column(Text)
    sender: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    deal_id: Mapped[uuid.UUID | None] = fk("deals.id", ondelete="SET NULL", nullable=True)
    status: Mapped[str] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = created_at()


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE", primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    request_hash: Mapped[str] = mapped_column(Text)
    response: Mapped[dict[str, Any]] = mapped_column()
    created_at: Mapped[datetime] = created_at()


class CrmSync(Base):
    __tablename__ = "crm_syncs"

    deal_id: Mapped[uuid.UUID] = fk("deals.id", ondelete="CASCADE", primary_key=True)
    firm_id: Mapped[uuid.UUID] = fk("firms.id", ondelete="CASCADE")
    status: Mapped[str] = mapped_column(Text)
    payload_hash: Mapped[str | None] = mapped_column(Text)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    firm_id: Mapped[uuid.UUID | None] = fk("firms.id", ondelete="CASCADE", nullable=True)
    queue: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column()
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    run_after: Mapped[datetime] = created_at()
    locked_by: Mapped[str | None] = mapped_column(Text)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class LLMCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    firm_id: Mapped[uuid.UUID | None] = fk("firms.id", ondelete="CASCADE", nullable=True)
    run_id: Mapped[uuid.UUID | None] = fk("runs.id", ondelete="SET NULL", nullable=True)
    stage: Mapped[str] = mapped_column(Text)
    unit_key: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_name: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    # none_as_null: a cleared body is SQL NULL, not the JSON value null.
    request: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_write_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 5))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    firm_id: Mapped[uuid.UUID | None] = fk("firms.id", ondelete="CASCADE", nullable=True)
    actor_id: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL", nullable=True)
    action: Mapped[str] = mapped_column(Text)
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    detail: Mapped[dict[str, Any]] = json_dict()
    ip: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = created_at()


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[uuid.UUID] = uuid_pk()
    suite: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = json_dict()
    metrics: Mapped[dict[str, Any]] = json_dict()
    cases: Mapped[list[Any]] = json_list()
    passed_gate: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
