"""Retention: what is deleted, and when (run daily by the worker, in a system session).

- Model-call bodies (prompts and answers) are cleared after LLM_LOG_RETENTION_DAYS; the
  row with tokens and cost stays for billing and audit.
- A firm with retention_days set loses deals untouched for that long, with their documents,
  memos, chat and stored files.
- Public pages and facts are removed once they have been expired for a while.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, null, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    Citation,
    Conversation,
    Deal,
    Document,
    Fact,
    Firm,
    LLMCall,
    Message,
    Run,
    Source,
)
from app.storage.blob import BlobStore, get_blob_store

PUBLIC_GRACE = timedelta(days=30)


def purge_expired(
    db: Session, settings: Settings, blobs: BlobStore | None = None
) -> dict[str, int]:
    now = datetime.now(UTC)
    cleared = db.execute(
        update(LLMCall)
        .where(
            LLMCall.created_at < now - timedelta(days=settings.llm_log_retention_days),
            LLMCall.request.is_not(None),
        )
        .values(request=null(), response=null())
    ).rowcount  # type: ignore[attr-defined]
    store = blobs or get_blob_store()
    deals_removed = 0
    blob_keys: list[str] = []
    for firm in db.scalars(select(Firm).where(Firm.retention_days.is_not(None))):
        cutoff = now - timedelta(days=int(firm.retention_days or 0))
        stale = select(Deal.id).where(
            Deal.firm_id == firm.id,
            Deal.updated_at < cutoff,
            ~exists().where(Document.deal_id == Deal.id, Document.created_at >= cutoff),
            ~exists().where(Run.deal_id == Deal.id, Run.created_at >= cutoff),
            ~exists().where(
                Message.conversation_id == Conversation.id,
                Conversation.deal_id == Deal.id,
                Message.created_at >= cutoff,
            ),
        )
        keys = db.scalars(select(Document.blob_key).where(Document.deal_id.in_(stale))).all()
        deals_removed += db.execute(delete(Deal).where(Deal.id.in_(stale))).rowcount  # type: ignore[attr-defined]
        blob_keys.extend(keys)
    old_public = now - PUBLIC_GRACE
    facts = db.execute(
        delete(Fact).where(Fact.firm_id.is_(None), Fact.expires_at < old_public)
    ).rowcount  # type: ignore[attr-defined]
    pages = db.execute(
        delete(Source).where(
            Source.firm_id.is_(None),
            Source.expires_at < old_public,
            ~exists().where(Citation.source_id == Source.id),  # still evidence for a memo
        )
    ).rowcount  # type: ignore[attr-defined]
    # Files go only once the rows are gone for good.
    db.commit()
    for key in blob_keys:
        store.delete(key)
    return {
        "llm_bodies": cleared,
        "deals": deals_removed,
        "public_facts": facts,
        "public_pages": pages,
    }
