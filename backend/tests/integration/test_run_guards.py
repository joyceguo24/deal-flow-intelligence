"""Guards that run before every model call of a run: cancellation, the firm's budget, and
whether this worker still holds the job. Plus the per-run lock that stops two workers
running the same run at once."""

from decimal import Decimal

from sqlalchemy import select, text, update

from app.config import get_settings
from app.db import session_scope, tenant_session
from app.models import Deal, Firm, Job, LLMCall, Run, RunStep
from app.pipeline import jobs
from app.services.runs import create_run
from tests.integration.helpers import drain, submit_deck
from tests.support.scripts import acme_script


def _triaged_deep_run(firm_id):
    result = submit_deck(firm_id)
    drain(acme_script())
    with tenant_session(firm_id) as db:
        run, _ = create_run(
            db, db.get(Deal, result.deal.id), "deep", get_settings(), requested_by=None
        )
        return run.id


def _on_first_research(effect):
    """acme_script, plus a side effect the first time the research step calls the model."""
    base, seen = acme_script(), []

    def script(request):
        if request.prompt_name == "research" and not seen:
            seen.append(True)
            effect()
        return base(request)

    return script


def _prompts(provider) -> list[str]:
    return [r.prompt_name for r in provider.requests]


def _step(firm_id, run_id, name):
    with tenant_session(firm_id) as db:
        return db.scalar(
            select(RunStep.status).where(RunStep.run_id == run_id, RunStep.step == name)
        )


def test_cancelling_stops_the_research_loop_at_the_next_model_call(make_firm):
    firm = make_firm()
    run_id = _triaged_deep_run(firm.id)

    def cancel():
        with session_scope() as db:
            db.execute(update(Run).where(Run.id == run_id).values(status="cancelled"))

    provider = drain(_on_first_research(cancel))
    assert _prompts(provider).count("research") == 1
    assert "synthesize" not in _prompts(provider)
    with tenant_session(firm.id) as db:
        assert db.get(Run, run_id).status == "cancelled"


def test_a_run_that_spends_its_budget_midway_waits_and_resumes(make_firm):
    firm = make_firm()
    run_id = _triaged_deep_run(firm.id)
    with session_scope() as db:
        db.get(Firm, firm.id).monthly_budget_usd = Decimal("5")

    def overspend():
        with session_scope() as db:
            db.add(
                LLMCall(
                    firm_id=firm.id,
                    stage="research",
                    provider="fake",
                    model="m",
                    prompt_name="research",
                    prompt_version="1",
                    status="ok",
                    cost_usd=Decimal("10"),
                )
            )

    provider = drain(_on_first_research(overspend))
    assert "synthesize" not in _prompts(provider)
    with tenant_session(firm.id) as db:
        run = db.get(Run, run_id)
        assert run.status == "waiting_budget"
    assert _step(firm.id, run_id, "research") == "pending"
    assert _step(firm.id, run_id, "parse") == "succeeded"
    with session_scope() as db:
        job = db.scalar(select(Job).where(Job.kind == "run", Job.status == "queued"))
        assert job is not None and job.attempts == 0
        db.get(Firm, firm.id).monthly_budget_usd = Decimal("1000")
        db.execute(update(Job).values(run_after=Job.created_at))
    provider = drain(acme_script())
    assert "parse" not in _prompts(provider)  # resumed, not restarted
    with tenant_session(firm.id) as db:
        assert db.get(Run, run_id).status == "succeeded"


def test_a_worker_that_lost_its_job_stops_before_the_next_model_call(make_firm):
    firm = make_firm()
    run_id = _triaged_deep_run(firm.id)

    def taken_over():
        # What recovery plus another worker's claim look like from this worker's side.
        with session_scope() as db:
            db.execute(update(Job).where(Job.kind == "run").values(locked_by="other-worker"))

    provider = drain(_on_first_research(taken_over), limit=1)
    assert _prompts(provider).count("research") == 1
    assert "synthesize" not in _prompts(provider)
    assert _step(firm.id, run_id, "research") != "succeeded"
    with tenant_session(firm.id) as db:
        assert db.get(Run, run_id).status == "running"  # the new owner carries on


def test_two_workers_never_run_the_same_run_at_once(make_firm):
    firm = make_firm()
    result = submit_deck(firm.id)
    with session_scope() as holder:
        assert jobs.try_lock_run(holder, result.run_id)  # another worker is mid-run
        provider = drain(acme_script(), limit=1)
        assert provider.requests == []
    with session_scope() as db:
        job = db.scalar(select(Job).where(Job.kind == "run"))
        assert job.status == "queued" and job.attempts == 0
        db.execute(update(Job).values(run_after=Job.created_at))
    drain(acme_script())
    with tenant_session(firm.id) as db:
        assert db.get(Run, result.run_id).status == "succeeded"


def test_chat_is_refused_when_the_budget_is_spent(member):
    analyst = member()
    result = submit_deck(analyst.firm.id)
    drain(acme_script())
    with session_scope() as db:
        db.get(Firm, analyst.firm.id).monthly_budget_usd = Decimal("0")
    conversation = analyst.client.post(f"/api/v1/deals/{result.deal.id}/conversations").json()
    response = analyst.client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"content": "ARR?"}
    )
    assert response.status_code == 429
    assert "budget" in response.json()["error"]["message"]
    with session_scope() as db:
        assert db.execute(text("SELECT count(*) FROM messages")).scalar_one() == 0
