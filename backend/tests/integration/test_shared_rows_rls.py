"""Shared public rows: every firm may read and add them, no firm may change or remove them,
and a chunk or fact always belongs to the same firm as its source."""

import uuid

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError

from app.db import session_scope, tenant_session
from app.models import Company, Fact, Source, SourceChunk
from app.research.ingest import NewSource, add_source

PAGE = "Acme Robotics raised a $4M seed round in 2025."


def _public(url: str = "https://news.example.test/a", **extra) -> tuple:
    with session_scope() as db:
        company = Company(domain=f"acme-{uuid.uuid4().hex[:8]}.example", name="Acme")
        db.add(company)
        db.flush()
        source = add_source(
            db,
            NewSource(
                kind="web",
                license_scope="public",
                title="News",
                text=PAGE,
                trust_rank=5,
                company_id=company.id,
                url=url,
                **extra,
            ),
        )
        return company.id, source.id


def test_a_firm_reads_and_adds_public_rows(make_firm):
    firm = make_firm()
    company_id, source_id = _public()
    with tenant_session(firm.id) as db:
        assert db.get(Source, source_id) is not None
        assert db.scalars(select(SourceChunk).where(SourceChunk.source_id == source_id)).all()
        db.add(
            Fact(
                company_id=company_id,
                source_id=source_id,
                field="seed",
                value="raised a $4M seed round",
                quote="raised a $4M seed round",
                char_start=14,
                char_end=37,
            )
        )


@pytest.mark.parametrize(
    "statement",
    [
        lambda sid: update(Source).where(Source.id == sid).values(title="Edited"),
        lambda sid: update(SourceChunk).where(SourceChunk.source_id == sid).values(text="x"),
        lambda sid: delete(SourceChunk).where(SourceChunk.source_id == sid),
        lambda sid: delete(Source).where(Source.id == sid),
    ],
    ids=["update-source", "update-chunk", "delete-chunk", "delete-source"],
)
def test_a_firm_cannot_change_or_remove_public_rows(make_firm, statement):
    firm = make_firm()
    _, source_id = _public()
    with tenant_session(firm.id) as db:
        result = db.execute(statement(source_id))
        assert result.rowcount == 0
    with session_scope() as db:
        source = db.get(Source, source_id)
        assert source.title == "News"
        chunk = db.scalars(select(SourceChunk).where(SourceChunk.source_id == source_id)).one()
        assert chunk.text == PAGE


def test_a_public_fact_cannot_be_rewritten(make_firm):
    firm = make_firm()
    company_id, source_id = _public()
    with session_scope() as db:
        fact = Fact(
            company_id=company_id,
            source_id=source_id,
            field="seed",
            value="raised a $4M seed round",
            quote="raised a $4M seed round",
            char_start=14,
            char_end=37,
        )
        db.add(fact)
        db.flush()
        fact_id = fact.id
    with tenant_session(firm.id) as db:
        assert db.execute(update(Fact).where(Fact.id == fact_id).values(value="$40M")).rowcount == 0
        assert db.execute(delete(Fact).where(Fact.id == fact_id)).rowcount == 0


def test_a_chunk_must_carry_its_sources_firm(make_firm):
    firm = make_firm()
    _, source_id = _public()
    with pytest.raises(DBAPIError, match="same firm as its source"), tenant_session(firm.id) as db:
        db.add(
            SourceChunk(
                source_id=source_id, firm_id=firm.id, ordinal=99, text="x", char_start=0, char_end=1
            )
        )
        db.flush()
    with pytest.raises(DBAPIError, match="match its source text"), tenant_session(firm.id) as db:
        # Planting public text into a shared source is refused the other way round too.
        db.add(
            SourceChunk(
                source_id=source_id,
                firm_id=None,
                ordinal=98,
                text="planted",
                char_start=0,
                char_end=7,
            )
        )
        db.flush()


def test_a_fact_quote_must_match_its_source(make_firm):
    firm = make_firm()
    company_id, source_id = _public()
    with pytest.raises(DBAPIError, match="match its source text"), tenant_session(firm.id) as db:
        db.add(
            Fact(
                company_id=company_id,
                source_id=source_id,
                field="seed",
                value="raised a $40M seed round",
                quote="raised a $40M seed round",
                char_start=14,
                char_end=38,
            )
        )
        db.flush()


def test_a_firm_can_retire_only_an_expired_public_page(make_firm):
    from datetime import UTC, datetime, timedelta

    firm = make_firm()
    _, fresh = _public("https://news.example.test/fresh")
    _, stale = _public(
        "https://news.example.test/stale", expires_at=datetime.now(UTC) - timedelta(days=1)
    )
    with tenant_session(firm.id) as db:
        retire = text("SELECT retire_public_page(:url)")
        assert db.execute(retire, {"url": "https://news.example.test/fresh"}).scalar_one() is False
        assert db.execute(retire, {"url": "https://news.example.test/stale"}).scalar_one() is True
    with session_scope() as db:
        assert db.get(Source, fresh).url == "https://news.example.test/fresh"
        assert db.get(Source, stale).url is None


def test_the_trigger_reveals_nothing_about_another_firms_text(make_firm):
    owner, prober = make_firm(), make_firm()
    with session_scope() as db:
        company = Company(domain=f"acme-{uuid.uuid4().hex[:8]}.example", name="Acme")
        db.add(company)
        db.flush()
        private = add_source(
            db,
            NewSource(
                kind="document",
                license_scope="firm",
                title="Deck",
                text="Secret ARR is $7M.",
                trust_rank=3,
                firm_id=owner.id,
                company_id=company.id,
            ),
        )
    errors = []
    for guess in ("Secret", "Wrong!"):
        with pytest.raises(DBAPIError) as caught, tenant_session(prober.id) as db:
            db.add(
                SourceChunk(
                    source_id=private.id,
                    firm_id=owner.id,
                    ordinal=50,
                    text=guess,
                    char_start=0,
                    char_end=6,
                )
            )
            db.flush()
        errors.append(str(caught.value.orig).splitlines()[0])
    assert errors[0] == errors[1]


def test_a_firm_cannot_add_a_public_page_that_never_expires(make_firm):
    firm = make_firm()
    with pytest.raises(DBAPIError), tenant_session(firm.id) as db:
        add_source(
            db,
            NewSource(
                kind="web",
                license_scope="public",
                title="Forever",
                text=PAGE,
                trust_rank=5,
                url="https://news.example.test/forever",
            ),
        )


def test_a_firm_cannot_rename_a_shared_company(make_firm):
    firm = make_firm()
    with session_scope() as db:
        company = Company(domain=f"acme-{uuid.uuid4().hex[:8]}.example", name="Acme")
        db.add(company)
        db.flush()
        company_id = company.id
    with pytest.raises(DBAPIError), tenant_session(firm.id) as db:
        db.execute(update(Company).where(Company.id == company_id).values(name="Hijacked"))
