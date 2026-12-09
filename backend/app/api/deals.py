"""Deals: submit materials, the pipeline view, a deal's detail, runs and memos.

Writes that start work return 202 with a run id; nothing waits on a model.
"""

import hashlib
from typing import Annotated

from fastapi import APIRouter, File, Form, Header, Query, Request, UploadFile, status
from sqlalchemy import select

from app.api.deps import AppSettings, CurrentPrincipal, DealDep, TenantDb
from app.api.uploads import read_limited
from app.errors import conflict, invalid, not_found
from app.models import IdempotencyKey, Memo
from app.models.deals import DOCUMENT_KINDS
from app.schemas.api import (
    DealOut,
    DealPage,
    DealUpdate,
    MemoOut,
    RunCreate,
    RunCreated,
    SubmitOut,
)
from app.services import audit
from app.services.companies import DomainError, canonical_domain
from app.services.deal_views import CursorError, deal_detail, list_deals, memo_view
from app.services.intake import (
    IncomingFile,
    IntakeError,
    Submission,
    add_documents,
    submit,
    validate_files,
)
from app.services.memos import latest_memo
from app.services.runs import create_run
from app.storage.blob import get_blob_store

router = APIRouter(tags=["deals"])
MAX_IDEMPOTENCY_KEY = 200


async def _files(request: Request, uploads: list[UploadFile], kind: str, limit: int):
    if kind not in DOCUMENT_KINDS:
        raise invalid(f"kind must be one of: {', '.join(DOCUMENT_KINDS)}")
    files = []
    for upload in uploads:
        data = await read_limited(request, upload, limit)
        files.append(IncomingFile(upload.filename or "document", data, kind))
    return tuple(files)


def _request_hash(domain: str, files: tuple[IncomingFile, ...]) -> str:
    digest = hashlib.sha256(domain.encode())
    for item in files:
        digest.update(item.kind.encode() + hashlib.sha256(item.data).digest())
    return digest.hexdigest()


@router.post("/deals", response_model=SubmitOut, status_code=status.HTTP_202_ACCEPTED)
async def submit_deal(
    request: Request,
    principal: CurrentPrincipal,
    db: TenantDb,
    settings: AppSettings,
    company_domain: Annotated[str, Form(max_length=300)],
    files: Annotated[list[UploadFile], File()],
    company_name: Annotated[str | None, Form(max_length=200)] = None,
    kind: Annotated[str, Form()] = "deck",
    idempotency_key: Annotated[str | None, Header(max_length=MAX_IDEMPOTENCY_KEY)] = None,
):
    try:
        domain = canonical_domain(company_domain)
    except DomainError as exc:
        raise invalid(str(exc)) from exc
    incoming = await _files(request, files, kind, settings.max_upload_bytes)
    request_hash = _request_hash(domain, incoming)
    if idempotency_key:
        seen = db.get(IdempotencyKey, (principal.firm_id, idempotency_key))
        if seen is not None:
            if seen.request_hash != request_hash:
                raise conflict("This Idempotency-Key was used for a different request.")
            return SubmitOut.model_validate(seen.response)
    try:
        result = submit(
            db,
            Submission(
                firm_id=principal.firm_id,
                domain=domain,
                company_name=company_name,
                origin="upload",
                files=incoming,
                submitted_by=principal.user_id,
            ),
            settings,
            get_blob_store(),
        )
    except IntakeError as exc:
        raise invalid(str(exc)) from exc
    out = SubmitOut(
        deal_id=result.deal.id,
        run_id=result.run_id,
        deal_created=result.deal_created,
        documents_added=len(result.documents_added),
        duplicates=result.duplicates,
    )
    if idempotency_key:
        db.add(
            IdempotencyKey(
                firm_id=principal.firm_id,
                key=idempotency_key,
                request_hash=request_hash,
                response=out.model_dump(mode="json"),
            )
        )
    db.commit()
    return out


@router.get("/deals", response_model=DealPage)
def pipeline(
    db: TenantDb,
    fit: Annotated[str | None, Query(pattern="^(prioritize|consider|pass|untriaged)$")] = None,
    stage: Annotated[
        str | None, Query(pattern="^(new|screening|diligence|passed|invested)$")
    ] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    try:
        return list_deals(db, fit=fit, stage=stage, query=q, cursor=cursor, limit=limit)
    except CursorError as exc:
        raise invalid(str(exc)) from exc


@router.get("/deals/{deal_id}", response_model=DealOut)
def get_deal(deal: DealDep, db: TenantDb):
    return deal_detail(db, deal)


@router.patch("/deals/{deal_id}", response_model=DealOut)
def update_deal(body: DealUpdate, deal: DealDep, db: TenantDb, principal: CurrentPrincipal):
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(deal, field, value)
    audit.record(
        db,
        firm_id=principal.firm_id,
        action="deal.updated",
        entity_type="deal",
        entity_id=deal.id,
        actor_id=principal.user_id,
        detail=changes,
        ip=principal.ip,
    )
    db.commit()
    return deal_detail(db, deal)


@router.post(
    "/deals/{deal_id}/documents", response_model=SubmitOut, status_code=status.HTTP_202_ACCEPTED
)
async def add_deal_documents(
    request: Request,
    deal: DealDep,
    db: TenantDb,
    principal: CurrentPrincipal,
    settings: AppSettings,
    files: Annotated[list[UploadFile], File()],
    kind: Annotated[str, Form()] = "data_room",
):
    incoming = await _files(request, files, kind, settings.max_upload_bytes)
    try:
        validate_files(incoming, settings)
    except IntakeError as exc:
        raise invalid(str(exc)) from exc
    added, duplicates = add_documents(
        db, deal, incoming, get_blob_store(), origin="upload", uploaded_by=principal.user_id
    )
    run_id = None
    if added:
        run, _ = create_run(db, deal, "triage", settings, requested_by=principal.user_id)
        run_id = run.id
    db.commit()
    return SubmitOut(
        deal_id=deal.id,
        run_id=run_id,
        deal_created=False,
        documents_added=len(added),
        duplicates=duplicates,
    )


@router.post(
    "/deals/{deal_id}/runs", response_model=RunCreated, status_code=status.HTTP_202_ACCEPTED
)
def start_run(
    body: RunCreate, deal: DealDep, db: TenantDb, principal: CurrentPrincipal, settings: AppSettings
):
    run, created = create_run(db, deal, body.tier, settings, requested_by=principal.user_id)
    if created:
        audit.record(
            db,
            firm_id=principal.firm_id,
            action=f"run.{body.tier}_requested",
            entity_type="run",
            entity_id=run.id,
            actor_id=principal.user_id,
            ip=principal.ip,
        )
    db.commit()
    return RunCreated(run_id=run.id, created=created)


@router.get("/deals/{deal_id}/memo", response_model=MemoOut)
def get_memo(
    deal: DealDep,
    db: TenantDb,
    principal: CurrentPrincipal,
    kind: Annotated[str | None, Query(pattern="^(triage|deep)$")] = None,
):
    memo = latest_memo(db, deal.id, kind)
    if memo is None:
        raise not_found("Memo")
    return memo_view(db, memo, principal.user_id)


@router.get("/deals/{deal_id}/memos", response_model=list[dict])
def memo_history(deal: DealDep, db: TenantDb):
    memos = db.scalars(
        select(Memo).where(Memo.deal_id == deal.id).order_by(Memo.created_at.desc())
    ).all()
    return [
        {
            "id": str(m.id),
            "run_id": str(m.run_id),
            "kind": m.kind,
            "fit_label": m.fit_label,
            "created_at": m.created_at.isoformat(),
        }
        for m in memos
    ]
