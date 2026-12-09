"""Intake: a startup's materials in, a deal and a queued triage run out.

Intake never calls a model. It stores the files, resolves the company, finds or creates
the firm's deal for it, and queues triage, all in one transaction, then returns. A deck
that arrives twice (forwarded by two partners, re-sent by the email provider) attaches to
the existing deal, and the same file twice is stored once.
"""

import hashlib
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Deal, Document
from app.models.deals import DOCUMENT_KINDS
from app.parsing.decks import SUPPORTED, is_supported
from app.services import audit
from app.services.companies import resolve_company
from app.services.runs import create_run
from app.storage.blob import BlobStore, firm_prefix

MAX_FILENAME = 200
MAX_FILES = 10


class IntakeError(Exception):
    """The submission cannot be accepted. The message is shown to the sender."""


@dataclass(frozen=True)
class IncomingFile:
    filename: str
    data: bytes
    kind: str = "deck"


@dataclass(frozen=True)
class Submission:
    firm_id: uuid.UUID
    domain: str
    company_name: str | None
    origin: str  # upload | email | api
    files: tuple[IncomingFile, ...]
    submitted_by: uuid.UUID | None = None
    flags: tuple[str, ...] = ()


@dataclass
class IntakeResult:
    deal: Deal
    deal_created: bool
    run_id: uuid.UUID | None
    documents_added: list[uuid.UUID] = field(default_factory=list)
    duplicates: int = 0


def validate_files(files: tuple[IncomingFile, ...], settings: Settings) -> None:
    if not files:
        raise IntakeError("Attach at least one document.")
    if len(files) > MAX_FILES:
        raise IntakeError(f"Send at most {MAX_FILES} documents at a time.")
    for item in files:
        if item.kind not in DOCUMENT_KINDS:
            raise IntakeError(f"Unknown document kind: {item.kind}")
        if not is_supported(item.filename):
            raise IntakeError(f"'{item.filename[:80]}' is not supported. Use one of: {SUPPORTED}.")
        if len(item.data) > settings.max_upload_bytes:
            raise IntakeError(f"'{item.filename[:80]}' is larger than {settings.max_upload_mb} MB.")
        if not item.data:
            raise IntakeError(f"'{item.filename[:80]}' is empty.")


def _find_or_create_deal(db: Session, sub: Submission, name: str) -> tuple[Deal, bool]:
    company = resolve_company(db, sub.domain)
    inserted = db.execute(
        insert(Deal)
        .values(
            firm_id=sub.firm_id,
            company_id=company.id,
            name=name or company.name,
            origin=sub.origin,
            created_by=sub.submitted_by,
            flags=list(sub.flags),
        )
        .on_conflict_do_nothing(index_elements=["firm_id", "company_id"])
        .returning(Deal.id)
    ).scalar_one_or_none()
    deal = db.scalar(select(Deal).where(Deal.firm_id == sub.firm_id, Deal.company_id == company.id))
    assert deal is not None
    return deal, inserted is not None


def add_documents(
    db: Session,
    deal: Deal,
    files: tuple[IncomingFile, ...],
    blobs: BlobStore,
    *,
    origin: str,
    uploaded_by: uuid.UUID | None,
) -> tuple[list[uuid.UUID], int]:
    """Store new files on a deal. Returns (new document ids, duplicates skipped)."""
    added: list[uuid.UUID] = []
    duplicates = 0
    for item in files:
        digest = hashlib.sha256(item.data).hexdigest()
        exists = db.scalar(
            select(Document.id).where(Document.deal_id == deal.id, Document.sha256 == digest)
        )
        if exists is not None:
            duplicates += 1
            continue
        key = blobs.put(item.data, prefix=firm_prefix(deal.firm_id))
        document = Document(
            firm_id=deal.firm_id,
            deal_id=deal.id,
            kind=item.kind,
            filename=item.filename.strip()[:MAX_FILENAME] or "document",
            blob_key=key,
            sha256=digest,
            size_bytes=len(item.data),
            origin=origin,
            uploaded_by=uploaded_by,
        )
        db.add(document)
        db.flush()
        added.append(document.id)
    return added, duplicates


def submit(db: Session, sub: Submission, settings: Settings, blobs: BlobStore) -> IntakeResult:
    """Accept a submission in the caller's (tenant) transaction."""
    validate_files(sub.files, settings)
    deal, created = _find_or_create_deal(db, sub, sub.company_name or "")
    added, duplicates = add_documents(
        db, deal, sub.files, blobs, origin=sub.origin, uploaded_by=sub.submitted_by
    )
    run_id = None
    if added:
        run, _ = create_run(db, deal, "triage", settings, requested_by=sub.submitted_by)
        run_id = run.id
    audit.record(
        db,
        firm_id=sub.firm_id,
        action="deal.submitted",
        entity_type="deal",
        entity_id=deal.id,
        actor_id=sub.submitted_by,
        detail={
            "origin": sub.origin,
            "new_deal": created,
            "documents": len(added),
            "duplicates": duplicates,
        },
    )
    return IntakeResult(
        deal=deal,
        deal_created=created,
        run_id=run_id,
        documents_added=added,
        duplicates=duplicates,
    )
