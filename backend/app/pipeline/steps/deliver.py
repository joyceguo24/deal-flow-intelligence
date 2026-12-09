"""Deliver: store the memo, update the deal, queue the CRM sync, and (when the firm asks
for it) queue deep research for deals triaged as prioritize.

Everything happens in one transaction, so a retried deliver never writes a second memo and
a CRM job exists only if the memo does.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.db import session_scope
from app.models import Deal, Firm
from app.pipeline.context import RunContext, StepFailed
from app.services import audit, crm
from app.services.companies import is_unresolved
from app.services.memos import MemoDraft, write_memo
from app.services.runs import create_run

SNAPSHOT_TITLE = "Key facts"


def _triage_draft(ctx: RunContext, out: dict[str, Any]) -> MemoDraft:
    company = out.get("company") or {}
    flags = out.get("red_flags") or []
    summary = company.get("one_liner") or ""
    return MemoDraft(
        kind="triage",
        sections=[
            {
                "key": "snapshot",
                "title": SNAPSHOT_TITLE,
                "summary": summary,
                "company": company,
                "red_flags": flags,
            }
        ],
        claims=list(out.get("claims") or []),
        fit_label=out.get("fit_label"),
        fit_reasons=list(out.get("fit_reasons") or []),
        founder_questions=[],
        dropped_claims=len((out.get("grounding") or {}).get("dropped") or []),
        thesis_version=ctx.thesis_version,
        template_version=None,
    )


def _deep_draft(ctx: RunContext, out: dict[str, Any]) -> MemoDraft:
    return MemoDraft(
        kind="deep",
        sections=list(out.get("sections") or []),
        claims=list(out.get("claims") or []),
        fit_label=out.get("fit_label"),
        fit_reasons=[
            {
                "criterion": "overall",
                "assessment": "unclear",
                "explanation": out.get("fit_rationale") or "",
                "citations": [],
            }
        ],
        founder_questions=list(out.get("founder_questions") or []),
        dropped_claims=int(out.get("dropped_claims") or 0),
        thesis_version=ctx.thesis_version,
        template_version=ctx.template_version,
    )


def _update_deal(db: Session, deal: Deal, draft: MemoDraft, out: dict[str, Any]) -> None:
    deal.fit_label = draft.fit_label
    deal.fit_reasons = draft.fit_reasons
    company = out.get("company") or {}
    if draft.kind == "triage":
        deal.summary = (company.get("one_liner") or deal.summary or "")[:500] or None
        name = (company.get("name") or "").strip()
        domain_name = deal.name.lower().startswith("pending-") or is_unresolved(deal.name)
        if name and (not deal.name or domain_name):
            deal.name = name[:200]
    if deal.stage == "new":
        deal.stage = "screening"


class DeliverStep:
    name = "deliver"

    def run(self, ctx: RunContext) -> dict[str, Any]:
        source_step = "triage" if ctx.tier == "triage" else "verify"
        out = ctx.output_of(source_step)
        draft = _triage_draft(ctx, out) if ctx.tier == "triage" else _deep_draft(ctx, out)
        deep_run_id = None
        with session_scope(ctx.session_factory) as db:
            deal = db.get(Deal, ctx.deal_id, with_for_update=True)
            firm = db.get(Firm, ctx.firm_id)
            if deal is None or firm is None:
                raise StepFailed("The deal no longer exists.")
            memo = write_memo(
                db, firm_id=ctx.firm_id, deal_id=ctx.deal_id, run_id=ctx.run_id, draft=draft
            )
            _update_deal(db, deal, draft, out)
            crm.queue_sync(db, firm, deal)
            if (
                ctx.tier == "triage"
                and draft.fit_label == "prioritize"
                and firm.auto_deep_on_prioritize
            ):
                run, _ = create_run(db, deal, "deep", ctx.settings, requested_by=None)
                deep_run_id = str(run.id)
            audit.record(
                db,
                firm_id=ctx.firm_id,
                action=f"memo.{draft.kind}_ready",
                entity_type="memo",
                entity_id=memo.id,
                detail={"deal_id": str(ctx.deal_id), "fit_label": draft.fit_label},
            )
            memo_id = str(memo.id)
        return {"memo_id": memo_id, "deep_run_id": deep_run_id}
