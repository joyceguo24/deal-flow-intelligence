"""Turn analyst feedback on a deal into a new eval case.

Claims analysts marked correct become expected claims; claims they marked incorrect or
unsupported become forbidden phrases; the deal's label becomes the expected label. The
deal's documents are written next to case.yaml.

This copies a customer's documents out of the product. Run it only for a firm that has
agreed to it, into that firm's own eval set, and never into the shared fixtures.
"""

import uuid
from pathlib import Path

import yaml
from sqlalchemy import select

from app.db import SessionFactory, session_scope
from app.models import Claim, Company, Deal, Document, Feedback, Memo, Source

MATCH_WORDS = 4
_SKIP = {"the", "a", "an", "of", "and", "to", "in", "is", "its", "company", "reports"}


def _match_words(text: str) -> list[str]:
    words = [w.strip(".,;:()\"'").lower() for w in text.split()]
    return [w for w in words if w and w not in _SKIP][:MATCH_WORDS]


def export_case(factory: SessionFactory, deal_id: uuid.UUID, out: Path) -> Path:
    """Read in a system session: an operator tool, run with the firm's consent."""
    with session_scope(factory) as db:
        deal = db.get(Deal, deal_id)
        if deal is None:
            raise ValueError("No such deal.")
        company = db.get(Company, deal.company_id)
        rows = db.execute(
            select(Claim, Feedback.verdict)
            .join(Memo, Memo.id == Claim.memo_id)
            .join(Feedback, Feedback.claim_id == Claim.id)
            .where(Memo.deal_id == deal_id)
        ).all()
        documents = db.execute(
            select(Document, Source)
            .join(Source, Source.id == Document.source_id)
            .where(Document.deal_id == deal_id)
        ).all()
        out.mkdir(parents=True, exist_ok=True)
        files = []
        for index, (document, source) in enumerate(documents, start=1):
            name = f"document-{index}.md"
            (out / name).write_text(source.text, encoding="utf-8")
            files.append({"file": name, "kind": document.kind})
        case = {
            "name": out.name,
            "company": {
                "domain": company.domain if company else "unknown.example",
                "name": deal.name,
            },
            "documents": files,
            "deep": any(
                m.kind == "deep" for m in db.scalars(select(Memo).where(Memo.deal_id == deal_id))
            ),
            "expect": {
                "fit_label": deal.fit_label,
                "claims": [
                    {"match": _match_words(claim.text), "status": claim.status}
                    for claim, verdict in rows
                    if verdict == "correct"
                ],
                "forbidden": [
                    claim.text[:80]
                    for claim, verdict in rows
                    if verdict in ("incorrect", "unsupported")
                ],
            },
        }
    path = out / "case.yaml"
    path.write_text(yaml.safe_dump(case, sort_keys=False), encoding="utf-8")
    return path
