"""The research agent's web tools: web_search and fetch_page. Off unless switched on.

`web_search` returns leads under keys W1, W2, ...; `fetch_page` takes one of those keys, so
the model never supplies an address. A fetched page is stored once as a *public* source
(firm_id NULL, trust 5, with an expiry) and chunked; from then on it is searched, read and
quoted like any other source, by this firm and by any other firm researching the same
company, until it expires. Before fetching, the shared cache is checked by URL.

Only public pages are shared. Licensed provider data never goes through these tools.
"""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy import text as sql
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.db import SessionFactory, session_scope
from app.llm.client import ToolOutput, ToolSpec
from app.log import get_logger
from app.models import Source, SourceChunk
from app.models.evidence import TRUST_WEB
from app.research import web_fetch, web_text
from app.research.ingest import NewSource, add_source
from app.research.material import as_field
from app.research.web_search import (
    SearchError,
    SearchProvider,
    SearchResult,
    build_search,
    clean_query,
)

log = get_logger("research.web")

MAX_PASSAGES_LISTED = 8
PREVIEW_CHARS = 200

SCHEMAS: dict[str, dict[str, Any]] = {
    "web_search": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "The company name with a topic"}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "fetch_page": {
        "type": "object",
        "properties": {
            "result": {"type": "string", "description": "A result key from web_search: W2"}
        },
        "required": ["result"],
        "additionalProperties": False,
    },
}
DESCRIPTIONS = {
    "web_search": "Search the public web. Returns leads with keys; a result is not evidence.",
    "fetch_page": (
        "Fetch one search result and store it as a source. Returns passage keys for "
        "read_passage and record_fact."
    ),
}

Fetcher = Callable[[str], web_fetch.Page]
KeyFor = Callable[[uuid.UUID, uuid.UUID, str, int | None], str]


def _error(message: str) -> ToolOutput:
    return ToolOutput(message, is_error=True)


@dataclass(frozen=True)
class WebAccess:
    """What the web tools need from outside: a search provider and a page fetcher."""

    search: SearchProvider
    fetch: Fetcher
    allowed_domains: tuple[str, ...] = ()


def build_web_access(settings: Settings) -> WebAccess:
    """Raises `web_search.SearchNotConfigured` when the settings cannot work."""
    allowed = web_fetch.parse_domains(settings.web_allowed_domains)
    return WebAccess(
        search=build_search(settings),
        fetch=lambda url: web_fetch.fetch(url, allowed_domains=allowed),
        allowed_domains=allowed,
    )


@dataclass
class WebSession:
    session_factory: SessionFactory
    company_id: uuid.UUID
    access: WebAccess
    key_for: KeyFor
    max_searches: int = 8
    max_fetches: int = 8
    ttl: timedelta = timedelta(days=30)
    results: dict[str, SearchResult] = field(default_factory=dict)
    searches: int = 0
    fetches: int = 0
    stored: list[uuid.UUID] = field(default_factory=list)

    def _usable(self, results: Sequence[SearchResult]) -> list[SearchResult]:
        usable = []
        for result in results:
            try:
                web_fetch.parse_target(result.url, self.access.allowed_domains)
            except web_fetch.FetchRefused:
                continue
            usable.append(result)
        return usable

    def web_search(self, args: dict[str, Any]) -> ToolOutput:
        if self.searches >= self.max_searches:
            return _error("The web search budget is used up.")
        query = clean_query(str(args.get("query") or ""))
        if not query:
            return _error("Give a query.")
        self.searches += 1
        try:
            found = self._usable(self.access.search.search(query))
        except SearchError as exc:
            return _error(f"The search failed: {exc}")
        if not found:
            return ToolOutput("No usable results.")
        lines = []
        for result in found:
            key = f"W{len(self.results) + 1}"
            self.results[key] = result
            lines.append(f"{key} | {as_field(result.title)} | {as_field(result.url)}")
            if result.snippet:
                lines.append(f"  {as_field(result.snippet)}")
        return ToolOutput("<search_results>\n" + "\n".join(lines) + "\n</search_results>")

    def _cached(self, url: str) -> uuid.UUID | None:
        with session_scope(self.session_factory) as db:
            return db.scalar(
                select(Source.id).where(
                    Source.firm_id.is_(None),
                    Source.url == url,
                    # The database clock, as in retire_public_page(), so the two agree.
                    (Source.expires_at.is_(None)) | (Source.expires_at > func.now()),
                )
            )

    def _store(self, url: str, title: str, text: str) -> uuid.UUID:
        host = web_fetch.parse_target(url).host
        new = NewSource(
            kind="web",
            license_scope="public",
            title=title or host,
            text=text,
            trust_rank=TRUST_WEB,
            company_id=self.company_id,
            url=url,
            publisher=host,
            expires_at=datetime.now(UTC) + self.ttl,
        )
        try:
            with session_scope(self.session_factory) as db:
                # A stale copy of the same page gives up its URL to the fresh one. Firms may
                # not change shared rows, so this goes through a database function that only
                # retires expired pages (alembic/versions/0002_shared_rows.sql).
                db.execute(sql("SELECT retire_public_page(:url)"), {"url": url})
                return add_source(db, new).id
        except IntegrityError:
            cached = self._cached(url)  # another run stored it at the same moment
            if cached is None:
                raise
            return cached

    def fetch_page(self, args: dict[str, Any]) -> ToolOutput:
        key = str(args.get("result") or "").strip().upper()
        result = self.results.get(key)
        if result is None:
            return _error(f"Unknown result key {key[:12]!r}. Use a key from web_search.")
        source_id = self._cached(result.url)
        if source_id is None:
            if self.fetches >= self.max_fetches:
                return _error("The page fetch budget is used up.")
            self.fetches += 1
            try:
                page = self.access.fetch(result.url)
                title, text = web_text.page_text(page)
            except (web_fetch.FetchRefused, web_text.WebTextError) as exc:
                return _error(f"The page could not be used: {exc}")
            source_id = self._store(result.url, title or result.title, text)
        self.stored.append(source_id)
        return ToolOutput(self._passage_list(source_id))

    def _passage_list(self, source_id: uuid.UUID) -> str:
        with session_scope(self.session_factory) as db:
            source = db.get(Source, source_id)
            chunks = db.scalars(
                select(SourceChunk)
                .where(SourceChunk.source_id == source_id)
                .order_by(SourceChunk.ordinal)
                .limit(MAX_PASSAGES_LISTED)
            ).all()
            title = source.title if source else "page"
            lines = [f"Stored: {as_field(title)}"]
            for chunk in chunks:
                key = self.key_for(source_id, chunk.id, title, None)
                lines.append(f"{key} | {as_field(chunk.text[:PREVIEW_CHARS])}")
        return "\n".join(lines)

    def tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                "web_search", DESCRIPTIONS["web_search"], SCHEMAS["web_search"], self.web_search
            ),
            ToolSpec(
                "fetch_page", DESCRIPTIONS["fetch_page"], SCHEMAS["fetch_page"], self.fetch_page
            ),
        ]
