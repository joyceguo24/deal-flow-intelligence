"""Read models for the API: the pipeline list, a deal's detail, a memo with its evidence."""

import base64
import json
import math
import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.db import get_session_factory, session_scope
from app.models import Company, CrmSync, Deal, Document, Feedback, Job, Memo, Run
from app.pipeline import jobs
from app.schemas.api import (
    CitationView,
    ClaimView,
    DealListItem,
    DealOut,
    DealPage,
    DocumentOut,
    MemoOut,
    RunSummary,
)
from app.services.memos import memo_claims

DEFAULT_ETA_SECONDS = {"triage": 90, "deep": 900}
RECENT_RUNS_FOR_ETA = 50


class CursorError(ValueError):
    pass


def encode_cursor(created_at: datetime, deal_id: uuid.UUID) -> str:
    raw = json.dumps([created_at.isoformat(), str(deal_id)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created, deal_id = json.loads(base64.urlsafe_b64decode(padded))
        return datetime.fromisoformat(created), uuid.UUID(deal_id)
    except (ValueError, TypeError) as exc:
        raise CursorError("The cursor is not valid.") from exc


def _latest_status(db: Session, deal_ids: list[uuid.UUID]) -> dict[tuple[uuid.UUID, str], str]:
    ranked = (
        select(
            Run.deal_id,
            Run.tier,
            Run.status,
            func.row_number()
            .over(partition_by=(Run.deal_id, Run.tier), order_by=Run.created_at.desc())
            .label("rank"),
        )
        .where(Run.deal_id.in_(deal_ids))
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.deal_id, ranked.c.tier, ranked.c.status).where(ranked.c.rank == 1)
    ).all()
    return {(r.deal_id, r.tier): r.status for r in rows}


def list_deals(
    db: Session,
    *,
    fit: str | None,
    stage: str | None,
    query: str | None,
    cursor: str | None,
    limit: int,
) -> DealPage:
    statement = select(Deal, Company.domain).join(Company, Company.id == Deal.company_id)
    if fit == "untriaged":
        statement = statement.where(Deal.fit_label.is_(None))
    elif fit:
        statement = statement.where(Deal.fit_label == fit)
    if stage:
        statement = statement.where(Deal.stage == stage)
    if query:
        pattern = f"%{query.strip()[:100]}%"
        statement = statement.where(or_(Deal.name.ilike(pattern), Company.domain.ilike(pattern)))
    if cursor:
        created, deal_id = decode_cursor(cursor)
        statement = statement.where(tuple_(Deal.created_at, Deal.id) < (created, deal_id))
    rows = db.execute(
        statement.order_by(Deal.created_at.desc(), Deal.id.desc()).limit(limit + 1)
    ).all()
    page = rows[:limit]
    statuses = _latest_status(db, [deal.id for deal, _ in page])
    items = [_list_item(deal, domain, statuses) for deal, domain in page]
    next_cursor = (
        encode_cursor(page[-1][0].created_at, page[-1][0].id) if len(rows) > limit else None
    )
    return DealPage(items=items, next_cursor=next_cursor)


def _list_item(deal: Deal, domain: str, statuses: dict[tuple[uuid.UUID, str], str]) -> DealListItem:
    return DealListItem(
        id=deal.id,
        name=deal.name,
        domain=domain,
        stage=deal.stage,
        fit_label=deal.fit_label,
        summary=deal.summary,
        origin=deal.origin,
        flags=list(deal.flags or []),
        created_at=deal.created_at,
        triage_status=statuses.get((deal.id, "triage")),
        deep_status=statuses.get((deal.id, "deep")),
    )


def _average_seconds(db: Session, tier: str) -> float:
    durations = db.scalars(
        select(func.extract("epoch", Run.finished_at - Run.started_at))
        .where(Run.tier == tier, Run.status == "succeeded", Run.started_at.is_not(None))
        .order_by(Run.finished_at.desc())
        .limit(RECENT_RUNS_FOR_ETA)
    ).all()
    values = [float(d) for d in durations if d is not None]
    return sum(values) / len(values) if values else DEFAULT_ETA_SECONDS[tier]


def eta_minutes(run: Run, average_seconds: float) -> int | None:
    """An honest estimate for a queued run: the jobs ahead of it (across all firms, read
    in a system session) times the recent average run time, spread over busy workers."""
    if run.status not in ("queued", "waiting_budget"):
        return None
    with session_scope(get_session_factory()) as system:
        job = system.scalar(
            select(Job).where(
                Job.kind == "run",
                Job.status == "queued",
                Job.payload["run_id"].astext == str(run.id),
            )
        )
        if job is None:
            return None
        ahead = jobs.queue_position(system, job.queue, job.id)
        workers = system.scalar(
            select(func.count(func.distinct(Job.locked_by))).where(
                Job.queue == job.queue, Job.status == "running"
            )
        )
    return max(1, math.ceil((ahead + 1) * average_seconds / max(1, int(workers or 0)) / 60))


def deal_detail(db: Session, deal: Deal) -> DealOut:
    domain = db.scalar(select(Company.domain).where(Company.id == deal.company_id)) or ""
    runs = db.scalars(
        select(Run).where(Run.deal_id == deal.id).order_by(Run.created_at.desc()).limit(20)
    ).all()
    averages: dict[str, float] = {}
    summaries = []
    for run in runs:
        summary = RunSummary.model_validate(run)
        if run.status in ("queued", "waiting_budget"):
            average = averages.setdefault(run.tier, _average_seconds(db, run.tier))
            summary.eta_minutes = eta_minutes(run, average)
        summaries.append(summary)
    documents = db.scalars(
        select(Document).where(Document.deal_id == deal.id).order_by(Document.created_at)
    ).all()
    sync = db.get(CrmSync, deal.id)
    statuses = {(r.deal_id, r.tier): r.status for r in reversed(runs)}
    base = _list_item(deal, domain, statuses)
    return DealOut(
        **base.model_dump(),
        fit_reasons=list(deal.fit_reasons or []),
        crm_record_id=deal.crm_record_id,
        crm_status=sync.status if sync else None,
        documents=[DocumentOut.model_validate(d) for d in documents],
        runs=summaries,
    )


def memo_view(db: Session, memo: Memo, user_id: uuid.UUID) -> MemoOut:
    rows = memo_claims(db, memo.id)
    mine = dict(
        db.execute(
            select(Feedback.claim_id, Feedback.verdict).where(
                Feedback.user_id == user_id, Feedback.claim_id.in_([c.id for c, _ in rows])
            )
        ).all()
    )
    claims = [
        ClaimView(
            id=claim.id,
            section_key=claim.section_key,
            text=claim.text,
            normalized_value=claim.normalized_value,
            claim_type=claim.claim_type,
            status=claim.status,
            high_stakes=claim.high_stakes,
            reviewer_verdict=claim.reviewer_verdict,
            my_feedback=mine.get(claim.id),
            citations=[
                CitationView(
                    source_id=source.id,
                    source_title=source.title,
                    source_kind=source.kind,
                    source_url=source.url,
                    founder_material=source.founder_material,
                    trust_rank=source.trust_rank,
                    retrieved_at=source.retrieved_at,
                    stance=citation.stance,
                    quote=citation.quote,
                    page=citation.page,
                    char_start=citation.char_start,
                    char_end=citation.char_end,
                )
                for citation, source in evidence
            ],
        )
        for claim, evidence in rows
    ]
    return MemoOut(
        id=memo.id,
        run_id=memo.run_id,
        kind=memo.kind,
        fit_label=memo.fit_label,
        thesis_version=memo.thesis_version,
        template_version=memo.template_version,
        sections=list(memo.sections),
        fit_reasons=list(memo.fit_reasons),
        founder_questions=list(memo.founder_questions),
        dropped_claims=memo.dropped_claims,
        claims=claims,
        created_at=memo.created_at,
    )
