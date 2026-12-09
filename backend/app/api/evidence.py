"""Runs, sources, documents and claim feedback."""

from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import ClaimDep, CurrentPrincipal, DocumentDep, RunDep, SourceDep, TenantDb
from app.errors import conflict
from app.models import Feedback, RunStep
from app.models.operations import FINAL_RUN_STATUSES
from app.schemas.api import FeedbackIn, RunOut, RunSummary, SourceOut, StepOut
from app.services import audit
from app.storage.blob import get_blob_store

router = APIRouter(tags=["evidence"])
_DOWNLOAD_TYPES = {
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run: RunDep, db: TenantDb):
    steps = db.scalars(
        select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.ordinal)
    ).all()
    return RunOut(
        **RunSummary.model_validate(run).model_dump(),
        deal_id=run.deal_id,
        thesis_version=run.thesis_version,
        template_version=run.template_version,
        config=dict(run.config),
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        steps=[StepOut.model_validate(s) for s in steps],
    )


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel_run(run: RunDep, db: TenantDb, principal: CurrentPrincipal):
    if run.status in FINAL_RUN_STATUSES:
        raise conflict("This run has already ended.")
    run.status = "cancelled"
    audit.record(
        db,
        firm_id=principal.firm_id,
        action="run.cancelled",
        entity_type="run",
        entity_id=run.id,
        actor_id=principal.user_id,
        ip=principal.ip,
    )
    db.commit()
    return get_run(run, db)


@router.get("/sources/{source_id}", response_model=SourceOut)
def get_source(source: SourceDep):
    return source


@router.get("/documents/{document_id}/file")
def download_document(document: DocumentDep):
    data = get_blob_store().get(document.blob_key)
    extension = document.filename.rsplit(".", 1)[-1].lower() if "." in document.filename else ""
    safe_name = "".join(c for c in document.filename if c.isalnum() or c in "._- ")[:100]
    return Response(
        content=data,
        media_type=_DOWNLOAD_TYPES.get(extension, "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name or "document"}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put("/claims/{claim_id}/feedback", status_code=204)
def give_feedback(body: FeedbackIn, claim: ClaimDep, db: TenantDb, principal: CurrentPrincipal):
    """One verdict per user per claim; a second call replaces the first. Feedback becomes
    eval cases (app/evals/feedback.py)."""
    db.execute(
        insert(Feedback)
        .values(
            firm_id=principal.firm_id,
            claim_id=claim.id,
            user_id=principal.user_id,
            verdict=body.verdict,
            note=body.note,
        )
        .on_conflict_do_update(
            index_elements=["claim_id", "user_id"],
            set_={"verdict": body.verdict, "note": body.note},
        )
    )
    audit.record(
        db,
        firm_id=principal.firm_id,
        action="claim.feedback",
        entity_type="claim",
        entity_id=claim.id,
        actor_id=principal.user_id,
        detail={"verdict": body.verdict},
        ip=principal.ip,
    )
    db.commit()
