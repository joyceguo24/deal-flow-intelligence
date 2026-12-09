"""Creating runs. A run records every version it depends on, so any memo can be reproduced:
the thesis and template versions, the model ids, the prompt versions and key settings.

A run and its job are written in the caller's transaction: the job table is the outbox, so
a run is queued if and only if the transaction that created it commits.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.llm.factory import models_snapshot
from app.llm.prompts import prompt_versions
from app.models import Deal, Firm, LLMCall, Run, RunStep
from app.models.operations import ACTIVE_RUN_STATUSES
from app.pipeline import jobs
from app.services.firms import active_template, active_thesis

TRIAGE_STEPS = ("parse", "triage", "deliver")
DEEP_STEPS = ("parse", "research", "synthesize", "verify", "deliver")
STEPS = {"triage": TRIAGE_STEPS, "deep": DEEP_STEPS}
RUN_JOB = "run"


def steps_for(tier: str) -> tuple[str, ...]:
    return STEPS[tier]


def active_run(db: Session, deal_id: uuid.UUID, tier: str) -> Run | None:
    return db.scalar(
        select(Run).where(
            Run.deal_id == deal_id, Run.tier == tier, Run.status.in_(ACTIVE_RUN_STATUSES)
        )
    )


def _config(settings: Settings) -> dict[str, object]:
    return {
        "models": models_snapshot(settings),
        "prompts": prompt_versions(),
        "llm_mode": settings.llm_mode,
        "research_max_steps": settings.research_max_steps,
        "research_web_enabled": settings.research_web_enabled,
        "reviewer_enabled": settings.reviewer_enabled,
    }


def create_run(
    db: Session,
    deal: Deal,
    tier: str,
    settings: Settings,
    *,
    requested_by: uuid.UUID | None,
) -> tuple[Run, bool]:
    """Queue a run for a deal. Returns (run, created). If the deal already has an active
    run of this tier, that run is returned instead of a second one."""
    existing = active_run(db, deal.id, tier)
    if existing is not None:
        return existing, False
    thesis = active_thesis(db, deal.firm_id)
    template = active_template(db, deal.firm_id)
    run = Run(
        firm_id=deal.firm_id,
        deal_id=deal.id,
        tier=tier,
        thesis_version=thesis.version,
        template_version=template.version if tier == "deep" else None,
        config=_config(settings),
        requested_by=requested_by,
    )
    try:
        with db.begin_nested():
            db.add(run)
            db.flush()
    except IntegrityError:
        # Another request queued one at the same moment (runs_one_active).
        existing = active_run(db, deal.id, tier)
        if existing is None:
            raise
        return existing, False
    db.add_all(
        RunStep(run_id=run.id, firm_id=deal.firm_id, step=step, ordinal=index)
        for index, step in enumerate(steps_for(tier))
    )
    jobs.enqueue(
        db, queue=tier, kind=RUN_JOB, payload={"run_id": str(run.id)}, firm_id=deal.firm_id
    )
    db.flush()
    return run, True


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_spend(db: Session, firm_id: uuid.UUID) -> Decimal:
    """Model spend this calendar month (UTC) for a firm, from the call log."""
    total = db.scalar(
        select(func.coalesce(func.sum(LLMCall.cost_usd), 0)).where(
            LLMCall.firm_id == firm_id, LLMCall.created_at >= month_start()
        )
    )
    return Decimal(total or 0)


def over_budget(db: Session, firm_id: uuid.UUID) -> bool:
    """True once the firm has spent its monthly model budget."""
    firm = db.get(Firm, firm_id)
    return firm is not None and month_spend(db, firm_id) >= Decimal(firm.monthly_budget_usd)
