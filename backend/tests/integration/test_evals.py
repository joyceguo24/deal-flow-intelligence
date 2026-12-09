"""The golden suite runs end to end in fake mode and passes its gate; metrics catch problems."""

from pathlib import Path

from sqlalchemy import func, select

from app.config import get_settings
from app.db import get_session_factory, session_scope
from app.evals.cases import EvalCase, ExpectedClaim, load_suite
from app.evals.metrics import CaseOutcome, score_case, summarize
from app.evals.runner import run_suite
from app.models import Firm, Source


def test_the_golden_suite_passes_in_fake_mode(tmp_path):
    settings = get_settings()
    record = run_suite(settings, get_session_factory(), mode="fake")
    cases = {c["name"]: c for c in record.cases}
    assert set(cases) == {"lumen-grid", "harbor-health"}
    for case in cases.values():
        assert case["error"] is None, case["error"]
    assert record.passed_gate, record.metrics["gate_failures"]
    # The invented quotes were dropped by the checks, not kept.
    assert cases["lumen-grid"]["claims_dropped"] >= 1
    assert cases["harbor-health"]["conflicts_found"] == 1
    assert record.metrics["forbidden_hits"] == 0
    assert record.metrics["citation_precision"] == 1.0
    assert record.metrics["model_citation_precision"] < 1.0  # the planted quotes
    # Spend is read before the throwaway firm (and its call log) is deleted.
    assert cases["harbor-health"]["model_calls"] > cases["lumen-grid"]["model_calls"] > 0
    assert record.metrics["model_calls"] == sum(c["model_calls"] for c in cases.values())
    assert record.metrics["cost_usd"] == 0.0  # the fake provider is free
    # The model's reasons for its label are kept, so a label miss can be explained.
    reasons = cases["harbor-health"]["outcome"]["fit_reasoning"]
    assert "triage: Stage (meets): Raising a seed round." in reasons
    assert "deep: overall (unclear): Seed-stage, inside the thesis sectors." in reasons
    # Throwaway firms and their seeded public pages are gone.
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Firm)) == 0
        assert (
            db.scalar(select(func.count()).select_from(Source).where(Source.url.like("%#eval-%")))
            == 0
        )


def test_every_fixture_loads():
    cases = load_suite(get_settings().fixtures_dir)
    assert all(case.script_dir is not None for case in cases)


def _case(**kwargs) -> EvalCase:
    return EvalCase(
        name="x", directory=Path("."), domain="x.example", company_name="X", documents=(), **kwargs
    )


def test_metrics_fail_the_gate_on_a_wrong_label_and_a_forbidden_phrase():
    case = _case(
        fit_label="pass",
        claims=(ExpectedClaim(("ARR",), "corroborated"),),
        forbidden=("400 logos",),
    )
    outcome = CaseOutcome(
        "x",
        "prioritize",
        [{"text": "ARR is $2M; 400 logos", "status": "founder_reported"}],
        citations_checked=10,
        citations_failed=1,
        claims_dropped=1,
        shown_citations=10,
        shown_citations_ok=9,
    )
    score = score_case(case, outcome)
    assert score["label_agrees"] is False
    assert score["claims_found"] == 0  # right words, wrong status
    assert score["forbidden_hits"] == ["400 logos"]
    metrics = summarize([score])
    assert metrics["citation_precision"] == 0.9
    assert metrics["unsupported_claim_rate"] == 0.5
    assert not metrics["passed_gate"]
    assert len(metrics["gate_failures"]) >= 3


def test_triage_and_deep_labels_are_checked_separately():
    case = _case(fit_label="prioritize", deep_fit_label="prioritize")
    outcome = CaseOutcome(
        "x",
        "prioritize",
        [],
        citations_checked=0,
        citations_failed=0,
        claims_dropped=0,
        deep_fit_label="consider",
    )
    score = score_case(case, outcome)
    assert score["label_agrees"] is False
    assert (score["label_checks"], score["labels_agreeing"]) == (2, 1)
    assert summarize([score])["label_agreement"] == 0.5
