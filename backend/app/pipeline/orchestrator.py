"""Run one run: its steps in order, inside the worker.

Each step saves its output as a checkpoint (run_steps.output) when it succeeds. A run that
is picked up again, after a crash or a retry, resumes at the first step that has not
succeeded, so a failure in step 5 never pays again for step 3.

Before a run starts and before every model call, a guard checks that the run was not
cancelled, that the firm's monthly model budget is not spent, and that this worker still
holds the job. A run over budget waits (status waiting_budget) instead of failing and
resumes at the step it was in when the job is retried. A worker that lost its job stops
without touching the run, which now belongs to the worker that claimed it.
"""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select, update

from app.config import Settings
from app.db import SessionFactory, session_scope, tenant_factory
from app.llm.client import Provider
from app.llm.factory import build_llm_client
from app.log import get_logger
from app.models import Deal, LLMCall, Run, RunStep
from app.models.operations import FINAL_RUN_STATUSES
from app.pipeline.context import RunCancelled, RunContext, Step, StepFailed, utcnow
from app.research.web_tools import WebAccess
from app.services.runs import over_budget
from app.storage.blob import BlobStore, get_blob_store

log = get_logger("pipeline")

UNEXPECTED = "An unexpected error stopped this step. The details are in the server log."
BUDGET_MESSAGE = "This firm's monthly model budget is used up. The run waits until it is raised."


class OverBudget(Exception):
    """The firm has spent its monthly model budget. The run waits."""


class LockLost(Exception):
    """Another worker now holds this run's job. This worker stops and writes nothing more."""


def _guard(
    factory: SessionFactory,
    run_id: uuid.UUID,
    firm_id: uuid.UUID,
    still_owner: Callable[[], bool] | None,
) -> Callable[[], None]:
    """The check that runs before each step and each model call."""

    def check() -> None:
        if still_owner is not None and not still_owner():
            raise LockLost()
        with session_scope(factory) as db:
            if db.scalar(select(Run.status).where(Run.id == run_id)) == "cancelled":
                raise RunCancelled()
            if over_budget(db, firm_id):
                raise OverBudget(BUDGET_MESSAGE)

    return check


@dataclass(frozen=True)
class _Start:
    deal_id: uuid.UUID
    company_id: uuid.UUID
    tier: str
    thesis_version: int | None
    template_version: int | None
    config: dict


def _begin(factory: SessionFactory, run_id: uuid.UUID, firm_id: uuid.UUID) -> _Start | str:
    with session_scope(factory) as db:
        run = db.get(Run, run_id, with_for_update=True)
        if run is None:
            return "missing"
        if run.status in FINAL_RUN_STATUSES:
            return run.status
        if over_budget(db, firm_id):
            run.status = "waiting_budget"
            run.error = BUDGET_MESSAGE
            return "waiting_budget"
        deal = db.get(Deal, run.deal_id)
        if deal is None:
            return "missing"
        run.status = "running"
        run.error = None
        run.started_at = run.started_at or utcnow()
        return _Start(
            deal_id=run.deal_id,
            company_id=deal.company_id,
            tier=run.tier,
            thesis_version=run.thesis_version,
            template_version=run.template_version,
            config=dict(run.config),
        )


def _set_step(factory: SessionFactory, run_id: uuid.UUID, step: str, **values: object) -> None:
    with session_scope(factory) as db:
        db.execute(
            update(RunStep).where(RunStep.run_id == run_id, RunStep.step == step).values(**values)
        )


def _step_status(factory: SessionFactory, run_id: uuid.UUID, step: str) -> str:
    with session_scope(factory) as db:
        status = db.scalar(
            select(RunStep.status).where(RunStep.run_id == run_id, RunStep.step == step)
        )
    return status or "pending"


def _record_usage(factory: SessionFactory, run_id: uuid.UUID) -> None:
    """Tokens and cost of the run so far, from the call log."""
    with session_scope(factory) as db:
        totals = db.execute(
            select(
                func.coalesce(func.sum(LLMCall.input_tokens), 0),
                func.coalesce(func.sum(LLMCall.output_tokens), 0),
                func.coalesce(func.sum(LLMCall.cost_usd), 0),
            ).where(LLMCall.run_id == run_id)
        ).one()
        db.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(input_tokens=totals[0], output_tokens=totals[1], cost_usd=totals[2])
        )


def _finish(factory: SessionFactory, run_id: uuid.UUID, status: str, error: str | None) -> str:
    _record_usage(factory, run_id)
    with session_scope(factory) as db:
        run = db.get(Run, run_id, with_for_update=True)
        if run is None:
            return "missing"
        if run.status == "running":
            run.status = status
            run.error = error
            run.step = None
            run.finished_at = utcnow()
        return run.status


def _wait_for_budget(factory: SessionFactory, run_id: uuid.UUID, step: str) -> None:
    _set_step(factory, run_id, step, status="pending")
    _record_usage(factory, run_id)
    with session_scope(factory) as db:
        db.execute(
            update(Run)
            .where(Run.id == run_id, Run.status == "running")
            .values(status="waiting_budget", error=BUDGET_MESSAGE)
        )


def _run_step(ctx: RunContext, step: Step, guard: Callable[[], None]) -> str | None:
    """Run one step. Returns a final status if the run ends here. Raises OverBudget (the job
    is deferred) and LockLost (this worker stops)."""
    guard()  # before marking the step running, so a lost worker writes nothing
    factory = ctx.session_factory
    _set_step(factory, ctx.run_id, step.name, status="running", started_at=utcnow(), error=None)
    with session_scope(factory) as db:
        db.execute(update(Run).where(Run.id == ctx.run_id).values(step=step.name))
    try:
        output = step.run(ctx)
    except RunCancelled:
        _set_step(factory, ctx.run_id, step.name, status="pending")
        return "cancelled"
    except StepFailed as exc:
        log.warning("step_failed", run_id=str(ctx.run_id), step=step.name, error=str(exc))
        _set_step(factory, ctx.run_id, step.name, status="failed", error=str(exc)[:2000])
        return _finish(factory, ctx.run_id, "failed", str(exc)[:2000])
    _set_step(
        factory, ctx.run_id, step.name, status="succeeded", output=output, finished_at=utcnow()
    )
    return None


def fail_run(firm_id: uuid.UUID, run_id: uuid.UUID, message: str, base: SessionFactory) -> None:
    """Close a run that cannot go on (a crashed step on its last attempt, a lost worker)."""
    factory = tenant_factory(firm_id, base)
    with session_scope(factory) as db:
        run = db.get(Run, run_id, with_for_update=True)
        if run is None or run.status in FINAL_RUN_STATUSES:
            return
        run.status = "running"  # so that _finish closes it
    _finish(factory, run_id, "failed", message)


def execute_run(
    run_id: uuid.UUID,
    firm_id: uuid.UUID,
    *,
    settings: Settings,
    session_factory: SessionFactory,
    provider: Provider | None = None,
    blobs: BlobStore | None = None,
    web: WebAccess | None = None,
    steps: Sequence[Step] | None = None,
    still_owner: Callable[[], bool] | None = None,
) -> str:
    """Run or resume a run. Returns its status when this call ends. Raises OverBudget when
    the firm's budget is spent; unexpected errors propagate, so the job is retried."""
    from app.pipeline.registry import steps_for_tier

    factory = tenant_factory(firm_id, session_factory)
    start = _begin(factory, run_id, firm_id)
    if start == "waiting_budget":
        raise OverBudget(BUDGET_MESSAGE)
    if isinstance(start, str):
        return start
    guard = _guard(factory, run_id, firm_id, still_owner)
    ctx = RunContext(
        run_id=run_id,
        firm_id=firm_id,
        deal_id=start.deal_id,
        company_id=start.company_id,
        tier=start.tier,
        thesis_version=start.thesis_version,
        template_version=start.template_version,
        session_factory=factory,
        llm=build_llm_client(
            settings,
            factory,
            run_id=run_id,
            firm_id=firm_id,
            models=start.config.get("models"),
            provider=provider,
            before_call=guard,
        ),
        settings=settings,
        config=start.config,
        blobs=blobs or get_blob_store(),
        web=web,
    )
    for step in steps or steps_for_tier(start.tier):
        if _step_status(factory, run_id, step.name) == "succeeded":
            continue
        try:
            ended = _run_step(ctx, step, guard)
        except RunCancelled:
            return "cancelled"
        except OverBudget:
            _wait_for_budget(factory, run_id, step.name)
            raise
        except LockLost:
            log.warning("run_lock_lost", run_id=str(run_id), step=step.name)
            raise
        except Exception:
            log.exception("step_crashed", run_id=str(run_id), step=step.name)
            _set_step(factory, run_id, step.name, status="failed", error=UNEXPECTED)
            _record_usage(factory, run_id)
            raise
        if ended is not None:
            return ended
    return _finish(factory, run_id, "succeeded", None)
