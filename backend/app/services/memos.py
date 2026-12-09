"""Writing a run's memo, claims and citations, and reading them back for the API."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Citation, Claim, Memo, Source
from app.pipeline.render import claim_from_dict


@dataclass(frozen=True)
class MemoDraft:
    kind: str
    sections: list[dict[str, Any]]  # [{key, title, summary}]
    claims: list[dict[str, Any]]  # claim_to_dict rows, in order
    fit_label: str | None
    fit_reasons: list[dict[str, Any]]
    founder_questions: list[dict[str, Any]]
    dropped_claims: int
    thesis_version: int | None
    template_version: int | None


def write_memo(
    db: Session, *, firm_id: uuid.UUID, deal_id: uuid.UUID, run_id: uuid.UUID, draft: MemoDraft
) -> Memo:
    """Store the memo of a run. Idempotent: a retried deliver step finds the memo that an
    earlier attempt already wrote."""
    existing = db.scalar(select(Memo).where(Memo.run_id == run_id))
    if existing is not None:
        return existing
    memo = Memo(
        firm_id=firm_id,
        deal_id=deal_id,
        run_id=run_id,
        kind=draft.kind,
        template_version=draft.template_version,
        thesis_version=draft.thesis_version,
        fit_label=draft.fit_label,
        sections=draft.sections,
        fit_reasons=draft.fit_reasons,
        founder_questions=draft.founder_questions,
        dropped_claims=draft.dropped_claims,
    )
    db.add(memo)
    db.flush()
    ordinals: dict[str, int] = {}
    for row in draft.claims:
        section, verified = claim_from_dict(row)
        ordinals[section] = ordinals.get(section, 0) + 1
        claim = Claim(
            firm_id=firm_id,
            memo_id=memo.id,
            section_key=section,
            ordinal=ordinals[section],
            text=verified.text,
            normalized_value=verified.normalized_value,
            claim_type=verified.claim_type,
            status=verified.status,
            high_stakes=verified.high_stakes,
            reviewer_verdict=row.get("reviewer_verdict"),
        )
        db.add(claim)
        db.flush()
        db.add_all(
            Citation(
                firm_id=firm_id,
                claim_id=claim.id,
                source_id=c.source_id,
                stance=c.stance,
                quote=c.quote,
                char_start=c.char_start,
                char_end=c.char_end,
                page=c.page,
                repaired=c.repaired,
            )
            for c in verified.citations
        )
    db.flush()
    return memo


def latest_memo(db: Session, deal_id: uuid.UUID, kind: str | None = None) -> Memo | None:
    query = select(Memo).where(Memo.deal_id == deal_id)
    if kind is not None:
        query = query.where(Memo.kind == kind)
    return db.scalar(query.order_by(Memo.created_at.desc(), Memo.id.desc()).limit(1))


def memo_claims(
    db: Session, memo_id: uuid.UUID
) -> list[tuple[Claim, list[tuple[Citation, Source]]]]:
    claims = db.scalars(
        select(Claim).where(Claim.memo_id == memo_id).order_by(Claim.section_key, Claim.ordinal)
    ).all()
    rows = db.execute(
        select(Citation, Source)
        .join(Source, Source.id == Citation.source_id)
        .where(Citation.claim_id.in_([c.id for c in claims]))
        .order_by(Citation.stance.desc(), Source.trust_rank)
    ).all()
    by_claim: dict[uuid.UUID, list[tuple[Citation, Source]]] = {}
    for citation, source in rows:
        by_claim.setdefault(citation.claim_id, []).append((citation, source))
    return [(claim, by_claim.get(claim.id, [])) for claim in claims]
