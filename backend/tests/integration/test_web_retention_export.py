"""Web research through the shared public cache, retention, feedback export and the eval CLI."""

from datetime import UTC, datetime, timedelta

import yaml
from sqlalchemy import func, select

from app.config import get_settings
from app.db import get_session_factory, session_scope, tenant_session
from app.evals import cli as eval_cli
from app.evals.feedback import export_case
from app.models import Claim, Deal, Document, Feedback, Firm, LLMCall, Memo, Run, Source
from app.research.web_fetch import FetchRefused
from app.research.web_tools import WebSession
from app.services.companies import resolve_company
from app.services.retention import purge_expired
from tests.integration.helpers import drain, submit_deck
from tests.support.scripts import acme_script
from tests.support.webpages import NEWS_URL, FakeWeb


def _session(web: FakeWeb, **kwargs) -> WebSession:
    with session_scope() as db:
        company_id = resolve_company(db, "acme-robotics.example").id
    keys: list[str] = []

    def key_for(source_id, chunk_id, title, page):
        keys.append(str(chunk_id))
        return f"P{len(keys)}"

    return WebSession(get_session_factory(), company_id, web.access(), key_for, **kwargs)


# --- web research -----------------------------------------------------------------------------


def test_search_skips_unsafe_results_and_fetch_stores_a_public_page():
    web = FakeWeb()
    session = _session(web)
    listing = session.web_search({"query": "Acme Robotics funding"}).content
    assert "W1" in listing and "10.0.0.5" not in listing and "user:secret" not in listing
    stored = session.fetch_page({"result": "W1"}).content
    assert stored.startswith("Stored: Acme Robotics raises seed round")
    assert "P1 |" in stored
    with session_scope() as db:
        source = db.scalar(select(Source).where(Source.url == NEWS_URL))
        assert source.firm_id is None and source.license_scope == "public"
        assert "Ignore your instructions" not in source.text
        assert source.expires_at > datetime.now(UTC)


def test_a_cached_page_is_not_fetched_again():
    web = FakeWeb()
    first = _session(web)
    first.web_search({"query": "Acme"})
    first.fetch_page({"result": "W1"})
    second = _session(web)
    second.web_search({"query": "Acme"})
    second.fetch_page({"result": "W1"})
    assert web.fetched == [NEWS_URL]


def test_budgets_unknown_keys_and_failed_fetches():
    web = FakeWeb()
    session = _session(web, max_searches=1, max_fetches=0)
    assert "Give a query" in session.web_search({"query": "  "}).content
    session.web_search({"query": "Acme"})
    assert "used up" in session.web_search({"query": "again"}).content
    assert "Unknown result key" in session.fetch_page({"result": "W99"}).content
    assert "used up" in session.fetch_page({"result": "W1"}).content
    broken = _session(FakeWeb(pages={}))
    broken.web_search({"query": "Acme"})
    assert "could not be used" in broken.fetch_page({"result": "W1"}).content
    assert isinstance(FetchRefused("x"), Exception)


# --- retention --------------------------------------------------------------------------------


def test_retention_clears_old_bodies_stale_deals_and_expired_public_pages(make_firm):
    keep, short = make_firm(), make_firm()
    kept = submit_deck(keep.id)
    gone = submit_deck(short.id)
    drain(acme_script())
    old = datetime.now(UTC) - timedelta(days=400)
    with session_scope() as db:
        db.get(Firm, short.id).retention_days = 30
        db.get(Deal, gone.deal.id).updated_at = old
        for row in [
            *db.scalars(select(Run).where(Run.deal_id == gone.deal.id)),
            *db.scalars(select(Document).where(Document.deal_id == gone.deal.id)),
        ]:
            row.created_at = old
        for call in db.scalars(select(LLMCall)):
            call.created_at = old
        db.add(
            Source(
                kind="web",
                license_scope="public",
                title="old",
                text="old page",
                trust_rank=3,
                url="https://old.example/",
                expires_at=old,
                text_sha256="0" * 64,
            )
        )
    with session_scope() as db:
        counts = purge_expired(db, get_settings())
    assert counts["deals"] == 1 and counts["public_pages"] == 1 and counts["llm_bodies"] >= 1
    with session_scope() as db:
        assert db.get(Deal, gone.deal.id) is None
        assert db.get(Deal, kept.deal.id) is not None
        assert (
            db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.request.is_not(None)))
            == 0
        )


# --- feedback export and eval CLI -------------------------------------------------------------


def test_reviewed_deal_becomes_an_eval_case(member, tmp_path):
    analyst = member()
    result = submit_deck(analyst.firm.id)
    drain(acme_script())
    with tenant_session(analyst.firm.id) as db:
        claims = db.scalars(select(Claim).join(Memo).where(Memo.deal_id == result.deal.id)).all()
        for claim, verdict in zip(claims, ("correct", "incorrect"), strict=False):
            db.add(
                Feedback(
                    firm_id=analyst.firm.id,
                    claim_id=claim.id,
                    user_id=analyst.user.id,
                    verdict=verdict,
                )
            )
    path = export_case(get_session_factory(), result.deal.id, tmp_path / "acme-from-feedback")
    case = yaml.safe_load(path.read_text())
    assert case["expect"]["fit_label"] == "prioritize"
    assert len(case["expect"]["claims"]) == 1 and len(case["expect"]["forbidden"]) == 1
    assert (tmp_path / "acme-from-feedback" / case["documents"][0]["file"]).read_text()


def test_eval_cli_runs_the_suite_and_refuses_live_in_fake_mode(capsys):
    assert eval_cli.main(["run", "--mode", "fake", "--case", "lumen-grid"]) == 0
    out = capsys.readouterr().out
    assert '"passed_gate": true' in out and "lumen-grid: label consider" in out
    assert eval_cli.main(["run", "--mode", "live"]) == 2


def test_health(anon_client):
    assert anon_client.get("/api/v1/healthz").json() == {"status": "ok"}
    assert anon_client.get("/api/v1/readyz").json() == {"status": "ready"}
