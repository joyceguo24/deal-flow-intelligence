"""Chat with a deal: retrieve passages, stream the answer, then check its citations.

The answer cites passages inline as [K3: "exact words"]. Tokens stream to the analyst as
they are generated; when the answer is complete, every citation is checked against the
stored source (the same quote locator as memos), and the verified citations are sent and
saved with the message. A citation that does not check out is sent as unverified.

Retrieval is Postgres full-text search over the deal's sources and the public sources on
its company, in the firm's tenant session (row-level security keeps other firms out).
"""

import json
import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import SessionFactory, session_scope
from app.llm import prompts
from app.llm.client import LLMError, Provider, ProviderRequest, StreamDelta, StreamEnd
from app.llm.factory import build_provider, models_snapshot
from app.llm.pricing import cost_usd, load_prices
from app.log import get_logger
from app.models import Company, Conversation, Deal, LLMCall, Message, Source, SourceChunk
from app.research.material import as_data, as_field
from app.research.search import Hit, search_with_fallback
from app.validation.quotes import Span, locate

log = get_logger("chat")

PROMPT = "chat"
HISTORY_MESSAGES = 6
MAX_QUESTION = 2000
_CITATION = re.compile(r"\[(K\d+):\s*[\"“](.+?)[\"”]\]", re.DOTALL)
FALLBACK_ANSWER = "The answer could not be completed. Try again in a moment."


class ChatError(Exception):
    pass


@dataclass(frozen=True)
class Passage:
    key: str
    source_id: uuid.UUID
    title: str
    page: int | None
    text: str
    char_start: int = 0  # where the passage begins in its source


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def within_rate_limit(db: Session, user_id: uuid.UUID, settings: Settings) -> bool:
    limit = settings.chat_messages_per_user_per_hour
    if limit == 0:
        return True
    since = datetime.now(UTC) - timedelta(hours=1)
    sent = db.scalar(
        select(func.count())
        .select_from(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, Message.role == "user", Message.created_at >= since)
    )
    return int(sent or 0) < limit


def _passages(db: Session, deal: Deal, question: str, limit: int) -> list[Passage]:
    hits: list[Hit] = search_with_fallback(db, deal.id, deal.company_id, question, limit=limit)
    passages = [
        Passage(f"K{i}", h.source_id, h.title, h.page, h.text, h.char_start)
        for i, h in enumerate(hits, 1)
    ]
    if passages:
        return passages
    # Nothing matched: give the opening of the deal's most trusted documents instead.
    rows = db.execute(
        select(SourceChunk, Source)
        .join(Source, Source.id == SourceChunk.source_id)
        .where(Source.deal_id == deal.id)
        .order_by(Source.trust_rank, SourceChunk.ordinal)
        .limit(min(limit, 4))
    ).all()
    return [
        Passage(f"K{i}", source.id, source.title, chunk.page, chunk.text, chunk.char_start)
        for i, (chunk, source) in enumerate(rows, 1)
    ]


def _history(db: Session, conversation_id: uuid.UUID) -> str:
    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(HISTORY_MESSAGES)
    ).all()
    lines = [f"{m.role}: {as_data(m.content[:1500])}" for m in reversed(messages)]
    return "\n".join(lines) or "(none)"


def verify_citations(
    answer: str, passages: list[Passage], sources: dict[uuid.UUID, Source]
) -> list[dict[str, Any]]:
    by_key = {p.key: p for p in passages}
    citations: list[dict[str, Any]] = []
    for match in _CITATION.finditer(answer):
        key, quote = match.group(1), match.group(2)
        passage = by_key.get(key)
        source = sources.get(passage.source_id) if passage else None
        # Only inside the cited passage: a quote from elsewhere in the source does not
        # support what the answer says about this passage.
        found = locate(passage.text, quote) if passage and source else None
        span = (
            Span(found.start + passage.char_start, found.end + passage.char_start, found.repaired)
            if found and passage
            else None
        )
        citations.append(
            {
                "key": key,
                "quote": span.of(source.text) if span and source else quote[:500],
                "verified": span is not None,
                "source_id": str(passage.source_id) if passage else None,
                "title": passage.title if passage else None,
                "page": passage.page if passage else None,
                "char_start": span.start if span else None,
                "char_end": span.end if span else None,
            }
        )
    return citations


@dataclass
class ChatTurn:
    """One question and its streamed answer. Built in the request; streamed afterwards."""

    firm_id: uuid.UUID
    conversation_id: uuid.UUID
    deal_id: uuid.UUID
    request: ProviderRequest
    passages: list[Passage]
    session_factory: SessionFactory
    provider: Provider
    model_id: str
    settings: Settings

    def stream(self) -> Iterator[str]:
        pieces: list[str] = []
        end: StreamEnd | None = None
        started = time.perf_counter()
        try:
            for event in self.provider.stream(self.request):
                if isinstance(event, StreamDelta):
                    pieces.append(event.text)
                    yield sse("token", {"text": event.text})
                else:
                    end = event
        except (LLMError, Exception) as exc:  # the stream is already open: report in-band
            log.warning("chat_failed", error=str(exc)[:300])
            self._log(end, started, "error", str(exc))
            message_id = self._save(FALLBACK_ANSWER, [], status="failed")
            yield sse("error", {"message": FALLBACK_ANSWER, "message_id": message_id})
            return
        answer = "".join(pieces).strip()
        with session_scope(self.session_factory) as db:
            ids = {p.source_id for p in self.passages}
            sources = {s.id: s for s in db.scalars(select(Source).where(Source.id.in_(ids)))}
        citations = verify_citations(answer, self.passages, sources)
        self._log(end, started, "ok", None)
        message_id = self._save(answer, citations, status="complete")
        yield sse("citations", citations)
        yield sse("done", {"message_id": message_id})

    def _save(self, content: str, citations: list[dict[str, Any]], *, status: str) -> str:
        with session_scope(self.session_factory) as db:
            message = Message(
                firm_id=self.firm_id,
                conversation_id=self.conversation_id,
                role="assistant",
                content=content,
                citations=citations,
                status=status,
            )
            db.add(message)
            db.flush()
            return str(message.id)

    def _log(self, end: StreamEnd | None, started: float, status: str, error: str | None) -> None:
        usage = end.usage if end else None
        model = (end.model if end else "") or self.model_id
        prices = load_prices(self.settings.models_config_path)
        with session_scope(self.session_factory) as db:
            db.add(
                LLMCall(
                    firm_id=self.firm_id,
                    stage="chat",
                    unit_key=str(self.conversation_id),
                    provider=self.provider.name,
                    model=model,
                    prompt_name=self.request.prompt_name,
                    prompt_version=self.request.prompt_version,
                    request={"messages": list(self.request.messages)},
                    input_tokens=usage.input_tokens if usage else None,
                    output_tokens=usage.output_tokens if usage else None,
                    cost_usd=cost_usd(prices, model, usage) if usage else None,
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    status=status,
                    error=error[:2000] if error else None,
                )
            )


def start_turn(
    db: Session,
    session_factory: SessionFactory,
    conversation: Conversation,
    question: str,
    settings: Settings,
    provider: Provider | None = None,
) -> ChatTurn:
    """Save the question and prepare the model request (in the request's tenant session)."""
    question = question.strip()[:MAX_QUESTION]
    if not question:
        raise ChatError("Ask a question.")
    deal = db.get(Deal, conversation.deal_id)
    company = db.get(Company, deal.company_id) if deal else None
    if deal is None or company is None:
        raise ChatError("The deal no longer exists.")
    passages = _passages(db, deal, question, settings.chat_max_context_chunks)
    history = _history(db, conversation.id)
    db.add(
        Message(
            firm_id=deal.firm_id, conversation_id=conversation.id, role="user", content=question
        )
    )
    if conversation.title == "New conversation":
        conversation.title = question[:80]
    db.commit()
    rendered = "\n\n".join(
        f"{p.key} | {as_field(p.title)}{f' | p.{p.page}' if p.page else ''}\n"
        f"<document>\n{as_data(p.text)}\n</document>"
        for p in passages
    )
    prompt = prompts.render(
        PROMPT,
        deal=f"{as_field(deal.name)} | {company.domain} | fit: {deal.fit_label or 'not triaged'}",
        passages=rendered or "(no passages)",
        history=history,
        question=as_data(question),
    )
    models = models_snapshot(settings)
    request = ProviderRequest(
        kind="structured",
        model_role=prompt.model_role,
        model_id=models[prompt.model_role],
        prompt_name=prompt.name,
        prompt_version=prompt.version,
        system_blocks=prompt.system_blocks,
        messages=({"role": "user", "content": prompt.user_text},),
        max_tokens=prompt.max_tokens,
    )
    return ChatTurn(
        firm_id=deal.firm_id,
        conversation_id=conversation.id,
        deal_id=deal.id,
        request=request,
        passages=passages,
        session_factory=session_factory,
        provider=provider or build_provider(settings),
        model_id=models[prompt.model_role],
        settings=settings,
    )
