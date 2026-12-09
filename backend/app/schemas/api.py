"""Response and request bodies of the HTTP API."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.firm_config import MemoTemplateSpec, ThesisCriteria

FitLabel = Literal["prioritize", "consider", "pass"]
Stage = Literal["new", "screening", "diligence", "passed", "invested"]
Role = Literal["analyst", "associate", "partner", "admin"]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- access ---------------------------------------------------------------------------------


class UserOut(Out):
    id: uuid.UUID
    email: str
    name: str
    role: str
    is_active: bool = True


class MeOut(BaseModel):
    user: UserOut
    firm_id: uuid.UUID
    firm_name: str


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=120)
    role: Role
    password: str = Field(min_length=12, max_length=200)


class UserUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


# --- deals ----------------------------------------------------------------------------------


class RunSummary(Out):
    id: uuid.UUID
    tier: str
    status: str
    step: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    cost_usd: Decimal
    eta_minutes: int | None = None


class DealListItem(Out):
    id: uuid.UUID
    name: str
    domain: str
    stage: str
    fit_label: str | None
    summary: str | None
    origin: str
    flags: list[str]
    created_at: datetime
    triage_status: str | None = None
    deep_status: str | None = None


class DealPage(BaseModel):
    items: list[DealListItem]
    next_cursor: str | None


class DocumentOut(Out):
    id: uuid.UUID
    kind: str
    filename: str
    status: str
    error: str | None
    page_count: int | None
    hidden_text_chars: int
    source_id: uuid.UUID | None
    created_at: datetime


class DealOut(DealListItem):
    fit_reasons: list[dict[str, Any]]
    crm_record_id: str | None
    crm_status: str | None = None
    documents: list[DocumentOut] = []
    runs: list[RunSummary] = []


class DealUpdate(BaseModel):
    stage: Stage | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    crm_record_id: str | None = Field(default=None, max_length=200)


class SubmitOut(BaseModel):
    deal_id: uuid.UUID
    run_id: uuid.UUID | None
    deal_created: bool
    documents_added: int
    duplicates: int


class RunCreate(BaseModel):
    tier: Literal["triage", "deep"]


class RunCreated(BaseModel):
    run_id: uuid.UUID
    created: bool


class StepOut(Out):
    step: str
    status: str
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


class RunOut(RunSummary):
    deal_id: uuid.UUID
    thesis_version: int | None
    template_version: int | None
    config: dict[str, Any]
    input_tokens: int
    output_tokens: int
    steps: list[StepOut]


# --- memos ----------------------------------------------------------------------------------


class CitationView(BaseModel):
    source_id: uuid.UUID
    source_title: str
    source_kind: str
    source_url: str | None
    founder_material: bool
    trust_rank: int
    retrieved_at: datetime
    stance: str
    quote: str
    page: int | None
    char_start: int
    char_end: int


class ClaimView(BaseModel):
    id: uuid.UUID
    section_key: str
    text: str
    normalized_value: str | None
    claim_type: str
    status: str
    high_stakes: bool
    reviewer_verdict: str | None
    citations: list[CitationView]
    my_feedback: str | None = None


class MemoOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    kind: str
    fit_label: str | None
    thesis_version: int | None
    template_version: int | None
    sections: list[dict[str, Any]]
    fit_reasons: list[dict[str, Any]]
    founder_questions: list[dict[str, Any]]
    dropped_claims: int
    claims: list[ClaimView]
    created_at: datetime


class SourceOut(Out):
    id: uuid.UUID
    kind: str
    title: str
    url: str | None
    publisher: str | None
    trust_rank: int
    founder_material: bool
    license_scope: str
    text: str
    page_starts: list[int]
    retrieved_at: datetime


class FeedbackIn(BaseModel):
    verdict: Literal["correct", "incorrect", "unsupported", "missing_context"]
    note: str | None = Field(default=None, max_length=2000)


# --- chat -----------------------------------------------------------------------------------


class ConversationOut(Out):
    id: uuid.UUID
    deal_id: uuid.UUID
    title: str
    created_at: datetime


class MessageOut(Out):
    id: uuid.UUID
    role: str
    content: str
    citations: list[dict[str, Any]]
    status: str
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


# --- admin ----------------------------------------------------------------------------------


class ThesisOut(Out):
    version: int
    status: str
    criteria: dict[str, Any]
    created_at: datetime


class TemplateOut(Out):
    version: int
    status: str
    sections: list[dict[str, Any]]
    created_at: datetime


class ThesisIn(BaseModel):
    criteria: ThesisCriteria


class TemplateIn(BaseModel):
    template: MemoTemplateSpec


class FirmSettingsOut(BaseModel):
    name: str
    intake_address: str
    monthly_budget_usd: Decimal
    auto_deep_on_prioritize: bool
    retention_days: int | None
    crm_kind: str | None
    crm_url: str | None
    crm_secret_set: bool


class FirmSettingsIn(BaseModel):
    monthly_budget_usd: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    auto_deep_on_prioritize: bool | None = None
    retention_days: int | None = Field(default=None, ge=30, le=3650)
    clear_retention: bool = False
    crm_url: str | None = Field(default=None, max_length=500)
    crm_secret: str | None = Field(default=None, min_length=16, max_length=200)
    crm_disable: bool = False


class UsageOut(BaseModel):
    month_spend_usd: Decimal
    monthly_budget_usd: Decimal
    runs_by_tier: dict[str, int]
    average_cost_by_tier: dict[str, Decimal]
    citation_failure_rate: float | None
    feedback_counts: dict[str, int]


class AuditOut(Out):
    id: int
    actor_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    detail: dict[str, Any]
    created_at: datetime
