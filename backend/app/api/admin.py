"""Firm administration: thesis and template versions, users, settings, usage and audit.
Admins only, and only for their own firm."""

import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminPrincipal, AppSettings, TenantDb
from app.errors import conflict, invalid, not_found
from app.models import AuditLog, Feedback, Firm, MemoTemplate, Run, RunStep, Thesis, User
from app.schemas.api import (
    AuditOut,
    FirmSettingsIn,
    FirmSettingsOut,
    TemplateIn,
    TemplateOut,
    ThesisIn,
    ThesisOut,
    UsageOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import audit, firms
from app.services.runs import month_spend, month_start

router = APIRouter(prefix="/admin", tags=["admin"])


def _audit(db, principal, action: str, entity_type: str, entity_id=None, **detail) -> None:
    audit.record(
        db,
        firm_id=principal.firm_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=principal.user_id,
        detail=detail,
        ip=principal.ip,
    )


# --- thesis and template ----------------------------------------------------------------------


@router.get("/thesis", response_model=list[ThesisOut])
def thesis_versions(principal: AdminPrincipal, db: TenantDb):
    return db.scalars(select(Thesis).order_by(Thesis.version.desc())).all()


@router.post("/thesis", response_model=ThesisOut, status_code=201)
def publish_thesis(body: ThesisIn, principal: AdminPrincipal, db: TenantDb):
    thesis = firms.publish_thesis(db, principal.firm_id, body.criteria, principal.user_id)
    _audit(db, principal, "thesis.published", "thesis", thesis.id, version=thesis.version)
    db.commit()
    return thesis


@router.get("/template", response_model=list[TemplateOut])
def template_versions(principal: AdminPrincipal, db: TenantDb):
    return db.scalars(select(MemoTemplate).order_by(MemoTemplate.version.desc())).all()


@router.post("/template", response_model=TemplateOut, status_code=201)
def publish_template(body: TemplateIn, principal: AdminPrincipal, db: TenantDb):
    template = firms.publish_template(db, principal.firm_id, body.template, principal.user_id)
    _audit(db, principal, "template.published", "template", template.id, version=template.version)
    db.commit()
    return template


# --- users ----------------------------------------------------------------------------------


@router.get("/users", response_model=list[UserOut])
def list_users(principal: AdminPrincipal, db: TenantDb):
    return db.scalars(select(User).order_by(User.name)).all()


@router.post("/users", response_model=UserOut, status_code=201)
def add_user(body: UserCreate, principal: AdminPrincipal, db: TenantDb):
    try:
        with db.begin_nested():
            user = firms.create_user(
                db,
                principal.firm_id,
                email=body.email,
                name=body.name,
                role=body.role,
                password=body.password,
            )
    except IntegrityError as exc:
        raise conflict("A user with this email already exists.") from exc
    except firms.FirmConfigError as exc:
        raise invalid(str(exc)) from exc
    _audit(db, principal, "user.created", "user", user.id, role=body.role)
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, principal: AdminPrincipal, db: TenantDb):
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if user.id == principal.user_id and (
        body.is_active is False or body.role not in (None, "admin")
    ):
        raise conflict("You cannot remove your own admin access.")
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, value)
    _audit(db, principal, "user.updated", "user", user.id, **changes)
    db.commit()
    if body.is_active is False:
        from app.db import session_scope
        from app.services.auth import end_all_sessions

        with session_scope() as system:
            end_all_sessions(system, user.id)
    return user


# --- firm settings --------------------------------------------------------------------------


def _settings_out(firm: Firm, settings: AppSettings) -> FirmSettingsOut:
    crm = firm.crm or {}
    return FirmSettingsOut(
        name=firm.name,
        intake_address=f"deals+{firm.inbound_token}@{settings.inbound_email_domain}",
        monthly_budget_usd=firm.monthly_budget_usd,
        auto_deep_on_prioritize=firm.auto_deep_on_prioritize,
        retention_days=firm.retention_days,
        crm_kind=crm.get("kind"),
        crm_url=crm.get("url"),
        crm_secret_set=bool(crm.get("secret")),
    )


@router.get("/settings", response_model=FirmSettingsOut)
def get_settings_(principal: AdminPrincipal, db: TenantDb, settings: AppSettings):
    firm = db.get(Firm, principal.firm_id)
    assert firm is not None
    return _settings_out(firm, settings)


@router.patch("/settings", response_model=FirmSettingsOut)
def update_settings(
    body: FirmSettingsIn, principal: AdminPrincipal, db: TenantDb, settings: AppSettings
):
    firm = db.get(Firm, principal.firm_id)
    assert firm is not None
    if body.monthly_budget_usd is not None:
        firm.monthly_budget_usd = body.monthly_budget_usd
    if body.auto_deep_on_prioritize is not None:
        firm.auto_deep_on_prioritize = body.auto_deep_on_prioritize
    if body.retention_days is not None:
        firm.retention_days = body.retention_days
    if body.clear_retention:
        firm.retention_days = None
    crm = dict(firm.crm or {})
    if body.crm_disable:
        crm = {}
    if body.crm_url is not None:
        if not body.crm_url.startswith("https://"):
            raise invalid("The CRM webhook address must start with https://.")
        crm.update(kind="webhook", url=body.crm_url)
    if body.crm_secret is not None:
        crm["secret"] = body.crm_secret
    firm.crm = crm
    changed = body.model_dump(exclude_none=True, exclude={"crm_secret"})
    _audit(
        db,
        principal,
        "firm.settings_updated",
        "firm",
        firm.id,
        **{k: str(v) for k, v in changed.items()},
        crm_secret_changed=body.crm_secret is not None,
    )
    db.commit()
    return _settings_out(firm, settings)


# --- usage and audit ------------------------------------------------------------------------


@router.get("/usage", response_model=UsageOut)
def usage(principal: AdminPrincipal, db: TenantDb):
    firm = db.get(Firm, principal.firm_id)
    assert firm is not None
    since = month_start()
    rows = db.execute(
        select(Run.tier, func.count(), func.coalesce(func.avg(Run.cost_usd), 0))
        .where(Run.created_at >= since, Run.status == "succeeded")
        .group_by(Run.tier)
    ).all()
    checked = failed = 0
    for output in db.scalars(
        select(RunStep.output).where(
            RunStep.step.in_(("triage", "verify")), RunStep.finished_at >= since
        )
    ):
        grounding = (output or {}).get("grounding") or {}
        checked += int(grounding.get("citations_checked") or 0)
        failed += int(grounding.get("citations_failed") or 0)
    feedback = dict(
        db.execute(select(Feedback.verdict, func.count()).group_by(Feedback.verdict)).all()
    )
    return UsageOut(
        month_spend_usd=month_spend(db, principal.firm_id),
        monthly_budget_usd=firm.monthly_budget_usd,
        runs_by_tier={tier: int(count) for tier, count, _ in rows},
        average_cost_by_tier={
            tier: Decimal(avg).quantize(Decimal("0.0001")) for tier, _, avg in rows
        },
        citation_failure_rate=(failed / checked) if checked else None,
        feedback_counts={k: int(v) for k, v in feedback.items()},
    )


@router.get("/audit", response_model=list[AuditOut])
def audit_log(
    principal: AdminPrincipal,
    db: TenantDb,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
):
    query = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if before is not None:
        query = query.where(AuditLog.id < before)
    return db.scalars(query).all()
