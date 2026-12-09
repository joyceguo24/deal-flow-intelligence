"""Full-text search over the sources of one deal (and public sources on its company).

Postgres full-text search with `websearch_to_tsquery`, ranked by `ts_rank_cd`, ties broken
by the more trusted source and then the more recent one. Runs in a tenant session, so
row-level security already hides every other firm's sources; the deal filter narrows to
the one deal. Snippets use plain-text markers, never HTML.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

MAX_LIMIT = 12
MAX_QUERY_CHARS = 300
HEADLINE = "StartSel=[[, StopSel=]], MaxWords=40, MinWords=15, MaxFragments=2"

_SELECT = f"""
    SELECT c.id AS chunk_id, c.ordinal, c.page, c.text, c.char_start, c.char_end,
           s.id AS source_id, s.title, s.kind, s.trust_rank, s.founder_material, s.url,
           ts_rank_cd(c.tsv, q.query) AS rank,
           ts_headline('english', c.text, q.query, '{HEADLINE}') AS snippet
      FROM source_chunks c
      JOIN sources s ON s.id = c.source_id,
           (SELECT {{query}} AS query) q
     WHERE (s.deal_id = :deal_id
            OR (s.firm_id IS NULL AND s.company_id = :company_id
                AND (s.expires_at IS NULL OR s.expires_at > now())))
       AND c.tsv @@ q.query
     ORDER BY rank DESC, s.trust_rank ASC, s.retrieved_at DESC, c.id
     LIMIT :limit
"""
_ALL_WORDS = _SELECT.format(query="websearch_to_tsquery('english', :query)")
_ANY_WORD = _SELECT.format(
    query="replace(plainto_tsquery('english', :query)::text, '&', '|')::tsquery"
)


@dataclass(frozen=True)
class Hit:
    chunk_id: uuid.UUID
    ordinal: int
    page: int | None
    text: str
    char_start: int
    char_end: int
    source_id: uuid.UUID
    title: str
    kind: str
    trust_rank: int
    founder_material: bool
    url: str | None
    rank: float
    snippet: str


def search_deal(
    db: Session,
    deal_id: uuid.UUID,
    company_id: uuid.UUID,
    query: str,
    *,
    limit: int = 8,
    any_word: bool = False,
) -> list[Hit]:
    query = " ".join(query.split())[:MAX_QUERY_CHARS]
    if not query:
        return []
    params = {
        "deal_id": deal_id,
        "company_id": company_id,
        "query": query,
        "limit": max(1, min(limit, MAX_LIMIT)),
    }
    sql = _ANY_WORD if any_word else _ALL_WORDS
    return [Hit(**row._mapping) for row in db.execute(text(sql), params)]


def search_with_fallback(
    db: Session, deal_id: uuid.UUID, company_id: uuid.UUID, query: str, *, limit: int = 8
) -> list[Hit]:
    """All words first; if nothing matches, any of the words."""
    hits = search_deal(db, deal_id, company_id, query, limit=limit)
    return hits or search_deal(db, deal_id, company_id, query, limit=limit, any_word=True)
