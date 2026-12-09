"""Parse: every new document of the deal becomes a stored, chunked source.

Trust and independence by document kind:
- deck, other:   founder material, trust 3;
- data_room:     founder material (it comes from the company), trust 1 (financial records);
- call_notes:    the firm's own notes, not founder material, trust 1.
"""

from typing import Any

from sqlalchemy import select

from app.db import session_scope
from app.models import Deal, Document, Source
from app.models.evidence import TRUST_FIRM_DATA, TRUST_FOUNDER
from app.parsing.decks import ParseError, parse_document
from app.parsing.normalize import sha256_hex
from app.pipeline.context import RunContext, StepFailed
from app.research.ingest import NewSource, add_source

HIDDEN_TEXT_FLAG = "hidden_text"
_TRUST = {"deck": TRUST_FOUNDER, "other": TRUST_FOUNDER, "data_room": TRUST_FIRM_DATA}
_FOUNDER = {"deck": True, "other": True, "data_room": True, "call_notes": False}


class ParseStep:
    name = "parse"

    def run(self, ctx: RunContext) -> dict[str, Any]:
        with session_scope(ctx.session_factory) as db:
            pending = db.scalars(
                select(Document)
                .where(Document.deal_id == ctx.deal_id, Document.status == "received")
                .order_by(Document.created_at)
            ).all()
            todo = [(d.id, d.blob_key, d.filename, d.kind) for d in pending]
        parsed, failed, hidden_total = 0, [], 0
        for document_id, blob_key, filename, kind in todo:
            ctx.check_cancelled()
            try:
                result = parse_document(ctx.blobs.get(blob_key), filename)
            except (ParseError, FileNotFoundError) as exc:
                message = str(exc) if isinstance(exc, ParseError) else "The file is missing."
                self._mark_failed(ctx, document_id, message)
                failed.append({"document": filename, "error": message})
                continue
            self._store(ctx, document_id, filename, kind, result)
            parsed += 1
            hidden_total += result.hidden_chars
        with session_scope(ctx.session_factory) as db:
            usable = db.scalar(
                select(Document.id).where(
                    Document.deal_id == ctx.deal_id, Document.status == "parsed"
                )
            )
        if usable is None:
            reasons = "; ".join(f"{f['document']}: {f['error']}" for f in failed)
            raise StepFailed(f"No document of this deal could be read. {reasons}".strip())
        return {"parsed": parsed, "failed": failed, "hidden_text_chars": hidden_total}

    @staticmethod
    def _mark_failed(ctx: RunContext, document_id: object, message: str) -> None:
        with session_scope(ctx.session_factory) as db:
            document = db.get(Document, document_id)
            if document is not None:
                document.status = "failed"
                document.error = message[:500]

    @staticmethod
    def _store(ctx: RunContext, document_id: object, filename: str, kind: str, result) -> None:
        with session_scope(ctx.session_factory) as db:
            # The same text already on the deal (a re-exported copy): link, do not store.
            source = db.scalar(
                select(Source).where(
                    Source.deal_id == ctx.deal_id, Source.text_sha256 == sha256_hex(result.text)
                )
            ) or add_source(
                db,
                NewSource(
                    kind="document",
                    license_scope="firm",
                    title=filename,
                    text=result.text,
                    trust_rank=_TRUST.get(kind, TRUST_FIRM_DATA),
                    firm_id=ctx.firm_id,
                    deal_id=ctx.deal_id,
                    company_id=ctx.company_id,
                    founder_material=_FOUNDER.get(kind, True),
                    page_starts=result.page_starts,
                ),
            )
            document = db.get(Document, document_id)
            assert document is not None
            document.status = "parsed"
            document.source_id = source.id
            document.page_count = len(result.pages)
            document.hidden_text_chars = result.hidden_chars
            if result.hidden_chars:
                deal = db.get(Deal, ctx.deal_id, with_for_update=True)
                if deal is not None and HIDDEN_TEXT_FLAG not in deal.flags:
                    deal.flags = [*deal.flags, HIDDEN_TEXT_FLAG]
