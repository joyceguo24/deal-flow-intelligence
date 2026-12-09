"""Row-level security: the database itself keeps firms apart, whatever the code asks for."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.db import tenant_session
from app.models import Base, Company, Deal, Source, Thesis, User

FIRM_PRIVATE_EXEMPT = {"sessions", "eval_runs", "companies"}


def _deal(firm_id: uuid.UUID, domain: str) -> uuid.UUID:
    with tenant_session(firm_id) as db:
        company = Company(domain=domain, name=domain)
        db.add(company)
        db.flush()
        deal = Deal(firm_id=firm_id, company_id=company.id, name=domain, origin="upload")
        db.add(deal)
        db.flush()
        return deal.id


def test_every_table_with_a_firm_column_has_row_level_security(db):
    rows = db.execute(
        text(
            """
            SELECT c.relname, c.relrowsecurity,
                   (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policies
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
             WHERE c.relkind = 'r'
               AND EXISTS (SELECT 1 FROM pg_attribute a
                            WHERE a.attrelid = c.oid AND a.attname = 'firm_id'
                              AND NOT a.attisdropped)
            """
        )
    ).all()
    missing = [
        r.relname for r in rows if r.relname not in FIRM_PRIVATE_EXEMPT and not r.relrowsecurity
    ]
    no_policy = [r.relname for r in rows if r.relname not in FIRM_PRIVATE_EXEMPT and not r.policies]
    assert rows, "expected firm-scoped tables"
    assert missing == []
    assert no_policy == []


def test_models_cover_every_table(db):
    tables = set(
        db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).all()
    ) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)


def test_a_firm_cannot_read_another_firms_rows(make_firm):
    a, b = make_firm("Alpha Capital"), make_firm("Beta Partners")
    deal_a = _deal(a.id, "acme.test")
    with tenant_session(b.id) as db:
        assert db.get(Deal, deal_a) is None
        assert db.scalars(select(Deal)).all() == []
        # Raw SQL gets the same answer: the filter is in the database, not in the ORM.
        assert db.execute(text("SELECT count(*) FROM deals")).scalar_one() == 0
        theses = db.scalars(select(Thesis)).all()
        assert {t.firm_id for t in theses} == {b.id}
    with tenant_session(a.id) as db:
        assert db.get(Deal, deal_a) is not None


def test_a_firm_cannot_write_rows_for_another_firm(make_firm):
    a, b = make_firm(), make_firm()
    deal_a = _deal(a.id, "acme.test")
    with pytest.raises(ProgrammingError), tenant_session(b.id) as db:
        db.add(
            Source(
                firm_id=a.id,
                deal_id=deal_a,
                kind="document",
                license_scope="firm",
                title="planted",
                trust_rank=1,
                text="x",
                text_sha256="x",
            )
        )
        db.flush()


def test_a_firm_cannot_update_another_firms_rows(make_firm):
    a, b = make_firm(), make_firm()
    deal_a = _deal(a.id, "acme.test")
    with tenant_session(b.id) as db:
        changed = db.execute(
            text("UPDATE deals SET name = 'hijacked' WHERE id = :id"), {"id": deal_a}
        ).rowcount
    assert changed == 0


def test_public_sources_are_shared_but_firm_sources_are_not(make_firm):
    a, b = make_firm(), make_firm()
    deal_a = _deal(a.id, "acme.test")
    with tenant_session(a.id) as db:
        db.add_all(
            [
                Source(
                    kind="web",
                    license_scope="public",
                    title="Public page",
                    url="https://news.example/acme",
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                    trust_rank=4,
                    text="Acme raised a seed round.",
                    text_sha256="p",
                ),
                Source(
                    firm_id=a.id,
                    deal_id=deal_a,
                    kind="provider",
                    license_scope="firm",
                    title="Licensed record",
                    trust_rank=2,
                    text="Licensed numbers.",
                    text_sha256="l",
                ),
            ]
        )
    with tenant_session(b.id) as db:
        titles = db.scalars(select(Source.title)).all()
    assert titles == ["Public page"]


def test_licensed_data_cannot_be_stored_as_public(make_firm):
    a = make_firm()
    with pytest.raises(DBAPIError), tenant_session(a.id) as db:
        db.add(
            Source(
                kind="provider",
                license_scope="public",
                title="Licensed record",
                trust_rank=2,
                text="x",
                text_sha256="x",
            )
        )
        db.flush()


def test_firm_work_cannot_read_sessions(make_firm):
    a = make_firm()
    with pytest.raises(ProgrammingError), tenant_session(a.id) as db:
        db.execute(text("SELECT * FROM sessions")).all()


def test_the_audit_log_is_append_only(make_firm):
    a = make_firm()
    with tenant_session(a.id) as db:
        db.execute(
            text("INSERT INTO audit_log (firm_id, action, entity_type) VALUES (:f, 'x', 'deal')"),
            {"f": a.id},
        )
    with pytest.raises(ProgrammingError), tenant_session(a.id) as db:
        db.execute(text("DELETE FROM audit_log"))


def test_users_of_another_firm_are_invisible(make_firm, make_user):
    a, b = make_firm(), make_firm()
    make_user(a)
    with tenant_session(b.id) as db:
        assert db.scalars(select(User)).all() == []


def test_the_setting_does_not_leak_into_the_next_transaction(make_firm):
    a = make_firm()
    _deal(a.id, "acme.test")
    from app.db import get_session_factory

    session = get_session_factory()()
    try:
        # A system session on a pooled connection: no tenant setting is left behind.
        assert session.execute(text("SELECT app_firm()")).scalar_one() is None
        assert session.execute(text("SELECT current_user")).scalar_one() != "vci_tenant"
    finally:
        session.close()
