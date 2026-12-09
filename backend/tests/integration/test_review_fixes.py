"""Regression tests for the backend review: nothing private reaches shared rows, conflicts
survive, numbers need quotes, the company's own site is not independent, cited public
pages outlive their expiry."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.config import get_settings
from app.db import session_scope, tenant_factory, tenant_session
from app.models import Citation, Company, Fact, Source
from app.research.ingest import NewSource, add_source
from app.research.tools import ResearchSession
from app.schemas.llm import CitationOut, ClaimOut
from app.services.retention import purge_expired
from app.validation.grounding import GroundingReport, SourceRecord, ground_claim
from tests.integration.helpers import drain, submit_deck
from tests.support.scripts import acme_script

PAGE = "Acme Robotics raised a $4M seed round in 2025, according to filings."


def _public_page(company_id) -> Source:
    with session_scope() as db:
        return add_source(
            db,
            NewSource(
                kind="web",
                license_scope="public",
                title="News",
                text=PAGE,
                trust_rank=3,
                company_id=company_id,
                url="https://news.example.test/acme",
            ),
        )


def test_a_public_fact_keeps_only_text_from_the_public_page(make_firm):
    firm = make_firm()
    result = submit_deck(firm.id)
    drain(acme_script())
    source = _public_page(result.deal.company_id)
    session = ResearchSession(
        tenant_factory(firm.id), firm.id, result.deal.id, result.deal.company_id
    )
    with session_scope() as db:
        chunk_id = db.scalar(select(Source.id).where(Source.id == source.id))
    key = session.key_for(source.id, chunk_id, "News", None)
    out = session.record_fact(
        {
            "passage": key,
            "field": "Funding (per Project Falcon memo)",
            "value": "ARR $3.2M per the private deck",
            "quote": "raised a $4M seed round",
        }
    )
    assert out.content.startswith("Recorded")
    with session_scope() as db:
        fact = db.scalar(select(Fact).where(Fact.source_id == source.id))
        assert fact.firm_id is None
        assert fact.value == "raised a $4M seed round"
        assert fact.field == "funding_per_project_falcon_memo"
        assert "3.2M" not in fact.value


def test_shared_company_names_come_from_the_domain(member):
    analyst = member()
    import io

    from tests.support.decks import ACME_PAGES, pdf_deck

    analyst.client.post(
        "/api/v1/deals",
        data={"company_domain": "acme-robotics.example", "company_name": "Project Falcon (intro)"},
        files={"files": ("a.pdf", io.BytesIO(pdf_deck(ACME_PAGES)), "application/pdf")},
    )
    with session_scope() as db:
        company = db.scalar(select(Company).where(Company.domain == "acme-robotics.example"))
        assert company.name == "Acme Robotics"
    deals = analyst.client.get("/api/v1/deals").json()["items"]
    assert deals[0]["name"] == "Project Falcon (intro)"


def _record(key_id: str, text: str, *, founder=False, url=None, domain="acme.example"):
    return SourceRecord(
        id=key_id, text=text, founder_material=founder, url=url, company_domain=domain
    )


def test_the_companys_own_site_does_not_corroborate_its_deck():
    sources = {
        "D1": _record("d", "We have 42 customers.", founder=True),
        "S1": _record("s", "Acme has 42 customers today.", url="https://www.acme.example/about"),
    }
    claim = ClaimOut(
        text="The company has 42 customers.",
        claim_type="traction",
        normalized_value=None,
        nothing_found=False,
        citations=[
            CitationOut(source="D1", quote="We have 42 customers.", stance="supports"),
            CitationOut(source="S1", quote="Acme has 42 customers", stance="supports"),
        ],
    )
    verified = ground_claim(claim, sources, GroundingReport())
    assert verified is not None and verified.status == "founder_reported"


def test_a_claim_with_no_verified_quote_cannot_carry_a_number():
    claim = ClaimOut(
        text="No evidence of the $40M Series B was found.",
        claim_type="financial",
        normalized_value=None,
        nothing_found=True,
        citations=[],
    )
    report = GroundingReport()
    assert ground_claim(claim, {}, report) is None
    assert "number" in report.dropped[0]["reason"]


def test_a_rejected_conflict_is_kept_and_research_conflicts_become_questions(member):
    analyst = member()
    result = submit_deck(analyst.firm.id)
    drain(acme_script())
    source = _public_page(result.deal.company_id)
    with tenant_session(analyst.firm.id) as db:
        start = PAGE.index("raised a $4M seed round")
        db.add(
            Fact(
                company_id=result.deal.company_id,
                source_id=source.id,
                field="seed",
                value="raised a $4M seed round",
                quote="raised a $4M seed round",
                char_start=start,
                char_end=start + len("raised a $4M seed round"),
            )
        )
    analyst.client.post(f"/api/v1/deals/{result.deal.id}/runs", json={"tier": "deep"})
    base = acme_script(reviewer_rejects=True)

    def script(request):
        if (
            request.prompt_name == "research"
            and any(m.get("role") == "assistant" for m in request.messages)
            and sum(1 for m in request.messages if m.get("role") == "assistant") >= 3
        ):
            from app.llm.fake_client import FakeReply

            return FakeReply(
                tool_calls=(
                    {
                        "name": "finish",
                        "input": {
                            "summary": "s",
                            "conflicts": ["Headcount: deck 30, news 12"],
                            "unknowns": [],
                        },
                    },
                )
            )
        return base(request)

    drain(script)
    memo = analyst.client.get(f"/api/v1/deals/{result.deal.id}/memo?kind=deep").json()
    conflicting = [c for c in memo["claims"] if c["status"] == "conflicting"]
    assert conflicting, "the conflicting claim must survive the reviewer"
    questions = [q["question"] for q in memo["founder_questions"]]
    assert any("Headcount: deck 30, news 12" in q for q in questions)


def test_retention_keeps_an_expired_public_page_while_a_memo_cites_it(make_firm):
    firm = make_firm()
    result = submit_deck(firm.id)
    drain(acme_script())
    source = _public_page(result.deal.company_id)
    with tenant_session(firm.id) as db:
        citation = db.scalars(select(Citation)).first()
        citation.source_id = source.id
    old = datetime.now(UTC) - timedelta(days=400)
    with session_scope() as db:
        db.get(Source, source.id).expires_at = old
    with session_scope() as db:
        assert purge_expired(db, get_settings())["public_pages"] == 0
    with session_scope() as db:
        assert db.get(Source, source.id) is not None


def test_triage_prose_cannot_state_numbers_no_quote_holds(make_firm):
    from app.llm.fake_client import FakeReply
    from app.models import RunStep
    from tests.support.scripts import triage_answer

    firm = make_firm()
    result = submit_deck(firm.id)
    answer = triage_answer()
    answer["red_flags"] = ["Burn is $900K a month. Single founder."]
    answer["company"]["round_size_usd"] = 9_000_000
    answer["fit_reasons"][0]["explanation"] = "Raising a seed round. Valuation is $60M."

    drain(lambda r: FakeReply(data=answer) if r.prompt_name == "triage" else None)
    with tenant_session(firm.id) as db:
        output = db.scalar(
            select(RunStep.output).where(RunStep.run_id == result.run_id, RunStep.step == "triage")
        )
    assert output["red_flags"] == ["Single founder."]
    assert output["company"]["round_size_usd"] is None
    assert output["fit_reasons"][0]["explanation"] == "Raising a seed round."
    assert output["grounding"]["free_text_removed"] == 3


def test_deep_memo_prose_cannot_state_numbers_no_quote_holds(member):
    from app.llm.fake_client import FakeReply
    from app.models import Run, RunStep
    from tests.support.scripts import ARR_QUOTE, cite, memo_answer

    analyst = member("analyst")
    result = submit_deck(analyst.firm.id)
    drain(acme_script())
    analyst.client.post(f"/api/v1/deals/{result.deal.id}/runs", json={"tier": "deep"})
    memo = memo_answer()
    # One kept claim quotes the deck's ARR, so a summary may repeat that number.
    arr = {
        "text": "The company reports $2.0M ARR.",
        "claim_type": "financial",
        "normalized_value": None,
        "citations": [cite(ARR_QUOTE)],
        "nothing_found": False,
    }
    memo["sections"][0]["claims"].append(arr)
    memo["sections"][0]["summary"] = "ARR is $2.0M. Churn is 3% a month."
    memo["fit_rationale"] = "Inside the thesis on stage and sector. Valuation is $40M."
    base = acme_script()

    drain(lambda r: FakeReply(data=memo) if r.prompt_name == "synthesize" else base(r))
    with tenant_session(analyst.firm.id) as db:
        deep = db.scalar(select(Run.id).where(Run.deal_id == result.deal.id, Run.tier == "deep"))
        output = db.scalar(
            select(RunStep.output).where(RunStep.run_id == deep, RunStep.step == "verify")
        )
    assert output["sections"][0]["summary"] == "ARR is $2.0M."  # the deck quote holds $2.0M
    assert output["fit_rationale"] == "Inside the thesis on stage and sector."
    assert output["grounding"]["free_text_removed"] == 2
