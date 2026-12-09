"""Storing sources and their searchable chunks.

Text is extracted once and stored. Every later quote check runs against that stored text,
so a citation can always be shown exactly where it is in the source.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Source, SourceChunk
from app.parsing.decks import ParseError, page_of, parse_document
from app.parsing.normalize import sha256_hex

CHUNK_TARGET = 1200
CHUNK_CAP = 1800
MAX_TITLE = 300
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")


class IngestError(Exception):
    """The file cannot be used. The message is shown to the user."""


def extract_text(data: bytes, filename: str) -> str:
    """Plain text of a file (web research uses this for PDFs it fetches)."""
    try:
        return parse_document(data, filename).text
    except ParseError as exc:
        raise IngestError(str(exc)) from exc


def _trimmed(text: str, start: int, end: int) -> tuple[int, int] | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if end > start else None


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    bounds, start = [], 0
    for match in _PARAGRAPH_BREAK.finditer(text):
        bounds.append((start, match.start()))
        start = match.end()
    bounds.append((start, len(text)))
    return [span for a, b in bounds if (span := _trimmed(text, a, b)) is not None]


def _split_long(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Cut one over-long paragraph at sentence ends, or at spaces, under the hard cap."""
    pieces, cursor = [], start
    while end - cursor > CHUNK_CAP:
        window = text[cursor : cursor + CHUNK_CAP]
        breaks = [m.start() for m in _SENTENCE_BREAK.finditer(window)]
        cut = breaks[-1] if breaks and breaks[-1] > CHUNK_CAP // 3 else window.rfind(" ")
        cut = cut if cut > 0 else CHUNK_CAP
        pieces.append((cursor, cursor + cut))
        cursor += cut
        while cursor < end and text[cursor].isspace():
            cursor += 1
    if cursor < end:
        pieces.append((cursor, end))
    return pieces


def chunk_spans(text: str, page_starts: list[int] | None = None) -> list[tuple[int, int]]:
    """Chunks on paragraph boundaries, about 1,200 characters each (hard cap 1,800), as
    (start, end) offsets. A chunk never spans two pages, so each has one page number."""
    pieces = [
        piece
        for start, end in _paragraph_spans(text)
        for piece in (_split_long(text, start, end) if end - start > CHUNK_CAP else [(start, end)])
    ]
    starts = page_starts or []
    chunks: list[tuple[int, int]] = []
    for start, end in pieces:
        same_page = bool(chunks) and page_of(starts, chunks[-1][0]) == page_of(starts, start)
        if chunks and same_page and end - chunks[-1][0] <= CHUNK_TARGET:
            chunks[-1] = (chunks[-1][0], end)
        else:
            chunks.append((start, end))
    return chunks


@dataclass(frozen=True)
class NewSource:
    kind: str
    license_scope: str
    title: str
    text: str
    trust_rank: int
    firm_id: uuid.UUID | None = None
    deal_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    url: str | None = None
    publisher: str | None = None
    founder_material: bool = False
    page_starts: list[int] = field(default_factory=list)
    expires_at: datetime | None = None


def add_source(db: Session, new: NewSource) -> Source:
    """Store a source and its chunks in the current transaction."""
    source = Source(
        firm_id=new.firm_id,
        deal_id=new.deal_id,
        company_id=new.company_id,
        kind=new.kind,
        license_scope=new.license_scope,
        title=new.title.strip()[:MAX_TITLE] or "Untitled",
        url=new.url,
        publisher=(new.publisher or "").strip() or None,
        trust_rank=new.trust_rank,
        founder_material=new.founder_material,
        text=new.text,
        text_sha256=sha256_hex(new.text),
        page_starts=list(new.page_starts),
        expires_at=new.expires_at,
    )
    db.add(source)
    db.flush()
    pages = list(new.page_starts)
    db.add_all(
        SourceChunk(
            source_id=source.id,
            firm_id=new.firm_id,
            ordinal=index,
            page=page_of(pages, start) if pages else None,
            text=new.text[start:end],
            char_start=start,
            char_end=end,
        )
        for index, (start, end) in enumerate(chunk_spans(new.text, pages), start=1)
    )
    db.flush()
    return source
