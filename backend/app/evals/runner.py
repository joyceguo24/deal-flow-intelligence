"""Run the golden suite through the real pipeline.

Each case runs in a throwaway firm of its own (so evals never see customer data, and the
tenant checks apply to them too). The case's documents go through intake, triage and, when
the case asks, deep research, exactly as a real deal would; then the firm is deleted.

Modes: `fake` answers from each case's script.yaml (no network, no cost: CI uses this; it
tests the code around the model, not the model). `live` calls the configured model and
costs money: ask before running it, and quote the expected cost.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select

from app.config import Settings
from app.db import SessionFactory, session_scope, tenant_session
from app.evals.cases import EvalCase, load_suite
from app.evals.metrics import CaseOutcome, outcome_dict, score_case, summarize
from app.llm.client import Provider
from app.llm.fake_client import FakeProvider
from app.llm.scripted import load_script
from app.log import get_logger
from app.models import (
    Citation,
    Claim,
    Deal,
    Document,
    EvalRun,
    Fact,
    Firm,
    LLMCall,
    Memo,
    Run,
    RunStep,
    Source,
)
from app.models.evidence import TRUST_WEB
from app.pipeline.orchestrator import execute_run
from app.research.ingest import NewSource, add_source
from app.services.firms import create_firm, publish_thesis
from app.services.intake import IncomingFile, Submission, submit
from app.services.runs import create_run
from app.storage.blob import BlobStore, get_blob_store
from app.validation.quotes import locate

log = get_logger("evals")


def _provider(case: EvalCase, mode: str) -> Provider | None:
    if mode == "fake":
        return FakeProvider(script=load_script(case.script_dir) if case.script_dir else None)
    return None  # the provider for LLM_MODE


def _seed_public(firm_id: uuid.UUID, company_id: uuid.UUID, case: EvalCase) -> None:
    with tenant_session(firm_id) as db:
        for page in case.public_sources:
            text = str(page["text"])
            source = add_source(
                db,
                NewSource(
                    kind="web",
                    license_scope="public",
                    title=str(page.get("title") or page["url"]),
                    text=text,
                    trust_rank=int(page.get("trust_rank") or TRUST_WEB),
                    company_id=company_id,
                    url=f"{page['url']}#eval-{firm_id.hex[:8]}",
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                ),
            )
            for fact in page.get("facts") or []:
                span = locate(text, str(fact["quote"]))
                if span is None:
                    raise ValueError(f"{case.name}: fact quote not in its page: {fact['quote']}")
                db.add(
                    Fact(
                        company_id=company_id,
                        source_id=source.id,
                        field=str(fact["field"]),
                        value=str(fact["value"]),
                        quote=span.of(text),
                        char_start=span.start,
                        char_end=span.end,
                    )
                )


def _grounding(db: Any, run_ids: list[uuid.UUID]) -> tuple[int, int, int]:
    checked = failed = dropped = 0
    for output in db.scalars(
        select(RunStep.output).where(
            RunStep.run_id.in_(run_ids), RunStep.step.in_(("triage", "verify"))
        )
    ):
        grounding = (output or {}).get("grounding") or {}
        checked += int(grounding.get("citations_checked") or 0)
        failed += int(grounding.get("citations_failed") or 0)
        dropped += len(grounding.get("dropped") or [])
    return checked, failed, dropped


def _recheck_citations(db: Any, claim_ids: list[uuid.UUID]) -> tuple[int, int]:
    """Independently of the pipeline: is each stored quote at its stored place?"""
    rows = db.execute(
        select(Citation, Source.text)
        .join(Source, Source.id == Citation.source_id)
        .where(Citation.claim_id.in_(claim_ids))
    ).all()
    ok = sum(1 for c, text in rows if text[c.char_start : c.char_end] == c.quote)
    return len(rows), ok


def run_case(
    case: EvalCase, settings: Settings, factory: SessionFactory, mode: str, blobs: BlobStore
) -> CaseOutcome:
    with session_scope(factory) as db:
        firm = create_firm(
            db, f"eval {case.name} {uuid.uuid4().hex[:6]}", monthly_budget_usd=Decimal("1000")
        )
        firm_id = firm.id
    try:
        return _run_in_firm(case, settings, factory, mode, blobs, firm_id)
    except Exception as exc:
        log.exception("eval_case_failed", case=case.name)
        return CaseOutcome(case.name, None, [], 0, 0, 0, error=f"{type(exc).__name__}: {exc}")
    finally:
        _discard_firm(factory, firm_id, blobs)


def _run_in_firm(case, settings, factory, mode, blobs, firm_id) -> CaseOutcome:
    provider = _provider(case, mode)
    if case.thesis is not None:
        with tenant_session(firm_id, factory) as db:
            publish_thesis(db, firm_id, case.thesis, user_id=None)  # type: ignore[arg-type]
    files = tuple(IncomingFile(d.path.name, d.path.read_bytes(), d.kind) for d in case.documents)
    with tenant_session(firm_id, factory) as db:
        result = submit(
            db, Submission(firm_id, case.domain, case.company_name, "api", files), settings, blobs
        )
        if result.run_id is None:
            raise RuntimeError("Intake queued no triage run.")
        deal_id, company_id, triage_id = result.deal.id, result.deal.company_id, result.run_id
    _seed_public(firm_id, company_id, case)
    run_ids = [triage_id]
    execute_run(
        triage_id,
        firm_id,
        settings=settings,
        session_factory=factory,
        provider=provider,
        blobs=blobs,
    )
    if case.deep:
        with tenant_session(firm_id, factory) as db:
            deal = db.get(Deal, deal_id)
            assert deal is not None
            run, _ = create_run(db, deal, "deep", settings, requested_by=None)
            run_ids.append(run.id)
        execute_run(
            run.id,
            firm_id,
            settings=settings,
            session_factory=factory,
            provider=provider,
            blobs=blobs,
        )
    with tenant_session(firm_id, factory) as db:
        failures = [
            r.error
            for r in db.scalars(select(Run).where(Run.id.in_(run_ids)))
            if r.status != "succeeded"
        ]
        memos = db.scalars(
            select(Memo).where(Memo.deal_id == deal_id).order_by(Memo.created_at)
        ).all()
        claims = db.scalars(select(Claim).where(Claim.memo_id.in_([m.id for m in memos]))).all()
        checked, failed, dropped = _grounding(db, run_ids)
        shown, shown_ok = _recheck_citations(db, [c.id for c in claims])
        labels = {m.kind: m.fit_label for m in memos}  # the latest memo of each kind
        reasoning = [
            f"{m.kind}: {r.get('criterion')} ({r.get('assessment')}): {r.get('explanation')}"
            for m in memos
            for r in m.fit_reasons
        ]
        calls, cost = db.execute(
            select(func.count(LLMCall.id), func.coalesce(func.sum(LLMCall.cost_usd), 0))
        ).one()
    return CaseOutcome(
        name=case.name,
        fit_label=labels.get("triage"),
        deep_fit_label=labels.get("deep"),
        claims=[{"text": c.text, "status": c.status} for c in claims],
        citations_checked=checked,
        citations_failed=failed,
        claims_dropped=dropped,
        shown_citations=shown,
        shown_citations_ok=shown_ok,
        error="; ".join(f or "run failed" for f in failures) or None,
        model_calls=int(calls),
        cost_usd=float(cost or 0),
        fit_reasoning=reasoning,
    )


def _discard_firm(factory: SessionFactory, firm_id: uuid.UUID, blobs: BlobStore) -> None:
    with session_scope(factory) as db:
        for key in db.scalars(select(Document.blob_key).where(Document.firm_id == firm_id)):
            blobs.delete(key)
        firm = db.get(Firm, firm_id)
        if firm is not None:
            db.delete(firm)
        db.flush()  # the firm's citations go first; then nothing cites the seeded pages
        # Public pages seeded for this case are tagged with the firm, so they go too.
        db.execute(
            delete(Source).where(
                Source.firm_id.is_(None), Source.url.like(f"%#eval-{firm_id.hex[:8]}")
            )
        )


def run_suite(
    settings: Settings,
    factory: SessionFactory,
    *,
    mode: str = "fake",
    only: str | None = None,
    blobs: BlobStore | None = None,
) -> EvalRun:
    cases = load_suite(settings.fixtures_dir, only)
    store = blobs or get_blob_store()
    with session_scope(factory) as db:
        record = EvalRun(
            suite="golden", mode=mode, config={"only": only, "llm_mode": settings.llm_mode}
        )
        db.add(record)
        db.flush()
        record_id = record.id
    outcomes = [run_case(case, settings, factory, mode, store) for case in cases]
    scores = [score_case(case, outcome) for case, outcome in zip(cases, outcomes, strict=True)]
    metrics = summarize(scores)
    with session_scope(factory) as db:
        saved = db.get(EvalRun, record_id)
        assert saved is not None
        record = saved
        record.metrics = metrics
        record.cases = [
            {**score, "outcome": outcome_dict(o)} for score, o in zip(scores, outcomes, strict=True)
        ]
        record.passed_gate = bool(metrics["passed_gate"])
        record.finished_at = datetime.now(UTC)
        return record


def eval_job(worker: Any, job: Any) -> None:
    """Worker handler for an eval queued from the command line or CI."""
    run_suite(
        worker.settings,
        worker.session_factory,
        mode=str(job.payload.get("mode") or "fake"),
        only=job.payload.get("only"),
        blobs=worker.blobs,
    )
