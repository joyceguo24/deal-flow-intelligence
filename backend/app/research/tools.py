"""The research agent's tools over a deal's sources: search, read, record a fact, finish.

Passages are handed to the model under short keys (P1, P2, ...); the model never supplies a
database id. A fact is recorded only with a quote that is found in the passage's source,
and its offsets are computed here.

Facts from a public source are stored as public (firm_id NULL) with an expiry, so the next
firm to research the same company reuses them instead of paying for them again. Facts from
the firm's own or licensed material stay with the deal.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.db import SessionFactory, session_scope
from app.llm.client import ToolOutput, ToolSpec
from app.models import Fact, Source, SourceChunk
from app.research.material import as_data, as_field
from app.research.search import Hit, search_with_fallback
from app.validation.quotes import locate

MAX_FIELD = 80
MAX_VALUE = 400
MAX_QUOTE = 600
NEIGHBOR_CHUNKS = 1

SCHEMAS: dict[str, dict[str, Any]] = {
    "search_sources": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Words to look for"}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "read_passage": {
        "type": "object",
        "properties": {"passage": {"type": "string", "description": "A passage key: P3"}},
        "required": ["passage"],
        "additionalProperties": False,
    },
    "record_fact": {
        "type": "object",
        "properties": {
            "field": {"type": "string", "description": "Short name: arr, ceo background"},
            "value": {"type": "string"},
            "passage": {"type": "string", "description": "The passage key the quote is from"},
            "quote": {"type": "string", "description": "Exact words from that passage"},
        },
        "required": ["field", "value", "passage", "quote"],
        "additionalProperties": False,
    },
    "finish": {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "conflicts": {"type": "array", "items": {"type": "string"}},
            "unknowns": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["summary", "conflicts", "unknowns"],
        "additionalProperties": False,
    },
}
DESCRIPTIONS = {
    "search_sources": "Full-text search over this deal's documents and stored public pages.",
    "read_passage": "Read a passage (and the text around it) by its key.",
    "record_fact": "Record one fact with an exact quote from a passage you have read.",
    "finish": "End the research with a summary, the conflicts found and what is unknown.",
}


def _error(message: str) -> ToolOutput:
    return ToolOutput(message, is_error=True)


def source_label(kind: str, founder: bool, trust_rank: int) -> str:
    if founder:
        return f"founder material | trust {trust_rank}"
    return f"{kind} | trust {trust_rank}"


@dataclass(frozen=True)
class Passage:
    source_id: uuid.UUID
    chunk_id: uuid.UUID
    title: str
    page: int | None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "fact"


@dataclass
class ResearchSession:
    """The state of one research loop for one deal."""

    session_factory: SessionFactory  # a tenant factory for the deal's firm
    firm_id: uuid.UUID
    deal_id: uuid.UUID
    company_id: uuid.UUID
    public_fact_ttl: timedelta = timedelta(days=30)
    passages: dict[str, Passage] = field(default_factory=dict)
    facts: list[uuid.UUID] = field(default_factory=list)

    def key_for(self, hit_source: uuid.UUID, chunk: uuid.UUID, title: str, page: int | None) -> str:
        for key, passage in self.passages.items():
            if passage.chunk_id == chunk:
                return key
        key = f"P{len(self.passages) + 1}"
        self.passages[key] = Passage(hit_source, chunk, title, page)
        return key

    # --- tools ---------------------------------------------------------------------------

    def search_sources(self, args: dict[str, Any]) -> ToolOutput:
        query = str(args.get("query") or "").strip()
        if not query:
            return _error("Give a query.")
        with session_scope(self.session_factory) as db:
            hits = search_with_fallback(db, self.deal_id, self.company_id, query)
        if not hits:
            return ToolOutput("No passages match. Try other words.")
        return ToolOutput("\n".join(self._hit_line(hit) for hit in hits))

    def _hit_line(self, hit: Hit) -> str:
        key = self.key_for(hit.source_id, hit.chunk_id, hit.title, hit.page)
        page = f" | p.{hit.page}" if hit.page else ""
        label = source_label(hit.kind, hit.founder_material, hit.trust_rank)
        return f"{key} | {label}{page} | {as_field(hit.title)}\n  {as_field(hit.snippet)}"

    def read_passage(self, args: dict[str, Any]) -> ToolOutput:
        key = str(args.get("passage") or "").strip().upper()
        passage = self.passages.get(key)
        if passage is None:
            return _error(f"Unknown passage key {key[:12]!r}. Use a key from search_sources.")
        with session_scope(self.session_factory) as db:
            chunk = db.get(SourceChunk, passage.chunk_id)
            if chunk is None:
                return _error("That passage is no longer available.")
            around = db.scalars(
                select(SourceChunk.text)
                .where(
                    SourceChunk.source_id == chunk.source_id,
                    SourceChunk.ordinal.between(
                        chunk.ordinal - NEIGHBOR_CHUNKS, chunk.ordinal + NEIGHBOR_CHUNKS
                    ),
                )
                .order_by(SourceChunk.ordinal)
            ).all()
        page = f" | p.{passage.page}" if passage.page else ""
        body = as_data("\n\n".join(around))
        return ToolOutput(
            f"{key}{page} | {as_field(passage.title)}\n<document>\n{body}\n</document>"
        )

    def record_fact(self, args: dict[str, Any]) -> ToolOutput:
        key = str(args.get("passage") or "").strip().upper()
        passage = self.passages.get(key)
        if passage is None:
            return _error(f"Unknown passage key {key[:12]!r}.")
        name = " ".join(str(args.get("field") or "").split())[:MAX_FIELD]
        value = " ".join(str(args.get("value") or "").split())[:MAX_VALUE]
        quote = str(args.get("quote") or "")[:MAX_QUOTE]
        if not name or not value:
            return _error("Give a field and a value.")
        with session_scope(self.session_factory) as db:
            source = db.get(Source, passage.source_id)
            if source is None:
                return _error("That source is no longer available.")
            span = locate(source.text, quote)
            if span is None:
                return _error(
                    "The quote is not in that passage's source. Copy the words exactly, "
                    "or read the passage again."
                )
            public = source.firm_id is None
            # A public fact is shared with every firm. The model wrote `value` after reading
            # this firm's private material, so a shared fact keeps only text code found in
            # the public page: the located quote. The field name is reduced to a slug.
            if public:
                name = _slug(name)
                value = span.of(source.text)[:MAX_VALUE]
            fact = Fact(
                firm_id=None if public else self.firm_id,
                deal_id=None if public else self.deal_id,
                company_id=self.company_id,
                source_id=source.id,
                field=name,
                value=value,
                quote=span.of(source.text),
                char_start=span.start,
                char_end=span.end,
                expires_at=datetime.now(UTC) + self.public_fact_ttl if public else None,
            )
            db.add(fact)
            db.flush()
            self.facts.append(fact.id)
        return ToolOutput(f"Recorded: {as_field(name)} = {as_field(value)}")

    @staticmethod
    def finish(args: dict[str, Any]) -> ToolOutput:
        if not str(args.get("summary") or "").strip():
            return _error("Give a summary.")
        return ToolOutput("Research finished.")

    def tools(self) -> list[ToolSpec]:
        handlers = {
            "search_sources": self.search_sources,
            "read_passage": self.read_passage,
            "record_fact": self.record_fact,
            "finish": self.finish,
        }
        return [
            ToolSpec(name, DESCRIPTIONS[name], SCHEMAS[name], handler)
            for name, handler in handlers.items()
        ]
