"""The material a model is shown, under short keys, and the way back to real sources.

Deal documents get keys D1, D2, ...; other sources (public pages, provider records) get
S1, S2, .... The key map is saved with the step that used it, so the checks run later
resolve exactly the sources the model saw, and nothing else: a key that was not offered
cannot be cited.

Text is shown as stored (passed through `as_data`, which only defuses markup), with a page
marker line between pages, so that a quote copied from it matches the stored text.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Company, Fact, Source
from app.research.material import as_data, as_field
from app.research.tools import source_label
from app.validation.grounding import SourceRecord

DEFAULT_CHAR_BUDGET = 90_000


@dataclass
class Material:
    text: str
    keys: dict[str, uuid.UUID] = field(default_factory=dict)
    truncated: bool = False

    def key_map(self) -> dict[str, str]:
        return {key: str(source_id) for key, source_id in self.keys.items()}


def _paged(source: Source) -> str:
    starts: list[int] = list(source.page_starts or [])
    if len(starts) <= 1:
        return as_data(source.text)
    parts = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(source.text)
        parts.append(f"[page {index + 1}]\n{as_data(source.text[start:end].strip())}")
    return "\n".join(parts)


def _header(key: str, source: Source) -> str:
    pages = f" | {len(source.page_starts)} pages" if len(source.page_starts or []) > 1 else ""
    retrieved = source.retrieved_at.date().isoformat() if source.retrieved_at else "unknown"
    label = source_label(source.kind, source.founder_material, source.trust_rank)
    return f"{key} | {label}{pages} | retrieved {retrieved} | title: {as_field(source.title)}"


def deal_sources(db: Session, deal_id: uuid.UUID, *, founder_only: bool = False) -> list[Source]:
    query = select(Source).where(Source.deal_id == deal_id)
    if founder_only:
        query = query.where(Source.founder_material.is_(True))
    return list(db.scalars(query.order_by(Source.trust_rank, Source.created_at, Source.id)))


def build_material(
    sources: list[Source], *, char_budget: int = DEFAULT_CHAR_BUDGET, prefix: str = "D"
) -> Material:
    """Sources in trust order, until the budget is spent. A source is never cut in half:
    one that does not fit is left out and the material says so."""
    blocks: list[str] = []
    keys: dict[str, uuid.UUID] = {}
    used = 0
    truncated = False
    for source in sources:
        body = _paged(source)
        if used + len(body) > char_budget and keys:
            truncated = True
            continue
        key = f"{prefix}{len(keys) + 1}"
        keys[key] = source.id
        blocks.append(f"{_header(key, source)}\n<document>\n{body}\n</document>")
        used += len(body)
    if truncated:
        blocks.append("(Some documents were left out because the material is too long.)")
    return Material(text="\n\n".join(blocks), keys=keys, truncated=truncated)


def research_facts(
    db: Session, deal_id: uuid.UUID, company_id: uuid.UUID, offered: dict[str, uuid.UUID]
) -> tuple[str, dict[str, uuid.UUID]]:
    """The facts recorded for this deal, and current public facts for its company, each
    under the key of the source it came from (sources not yet offered get S keys)."""
    now = datetime.now(UTC)
    rows = db.execute(
        select(Fact, Source)
        .join(Source, Source.id == Fact.source_id)
        .where(
            Fact.company_id == company_id,
            or_(
                Fact.deal_id == deal_id,
                (Fact.firm_id.is_(None)) & ((Fact.expires_at.is_(None)) | (Fact.expires_at > now)),
            ),
        )
        .order_by(Source.trust_rank, Fact.fetched_at)
    ).all()
    keys = dict(offered)
    by_source = {source_id: key for key, source_id in keys.items()}
    lines = []
    for index, (fact, source) in enumerate(rows, start=1):
        key = by_source.get(source.id)
        if key is None:
            key = f"S{sum(1 for k in keys if k.startswith('S')) + 1}"
            keys[key] = source.id
            by_source[source.id] = key
        label = source_label(source.kind, source.founder_material, source.trust_rank)
        lines.append(
            f"F{index} | source {key} | {label} | {as_field(source.title)} | "
            f"{as_field(fact.field)}: {as_field(fact.value)}\n  quote: {as_field(fact.quote)}"
        )
    return "\n".join(lines) or "(no research facts)", keys


def source_records(
    db: Session, key_map: dict[str, Any], company_id: uuid.UUID | None = None
) -> dict[str, SourceRecord]:
    """The sources behind a saved key map, as the grounding checks need them. Read in the
    firm's tenant session, so a key that pointed at another firm's source finds nothing."""
    ids = {key: uuid.UUID(str(value)) for key, value in key_map.items()}
    rows = {s.id: s for s in db.scalars(select(Source).where(Source.id.in_(ids.values())))}
    company = db.get(Company, company_id) if company_id else None
    domain = company.domain if company else None
    records = {}
    for key, source_id in ids.items():
        source = rows.get(source_id)
        if source is None:
            continue
        records[key] = SourceRecord(
            id=source.id,
            text=source.text,
            founder_material=source.founder_material,
            url=source.url,
            page_starts=tuple(source.page_starts or ()),
            company_domain=domain,
        )
    return records
