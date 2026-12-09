"""Memo quality metrics, per case and for a suite, and the gate a change must pass.

- citation_precision:     citations shown to analysts whose quote is, re-checked here, at
                          the stored place in the stored source. Anything under 1.0 is a bug.
- model_citation_precision: citations that passed the checks / citations the model offered
                          (how often the model quotes accurately; informational).
- unsupported_claim_rate: claims dropped by the checks / claims the model made.
- label_agreement:        expected labels matched (triage, and the deep memo's when given).
- claim_recall:           expected facts found (with the expected status, when given).
- conflict_recall:        expected disagreements found as conflicting claims.
- forbidden_hits:         kept claims that contain a phrase that must never appear.
- model_calls, cost_usd:  what the case spent (informational; zero in fake mode).
"""

from dataclasses import asdict, dataclass, field
from typing import Any

from app.evals.cases import EvalCase

GATE = {
    "citation_precision": 1.0,
    "label_agreement": 0.8,
    "claim_recall": 0.8,
    "conflict_recall": 0.8,
}


@dataclass
class CaseOutcome:
    name: str
    fit_label: str | None  # the triage label
    claims: list[dict[str, Any]]  # {text, status}
    citations_checked: int
    citations_failed: int
    claims_dropped: int
    shown_citations: int = 0
    shown_citations_ok: int = 0
    error: str | None = None
    notes: list[str] = field(default_factory=list)
    model_calls: int = 0
    cost_usd: float = 0.0
    fit_reasoning: list[str] = field(default_factory=list)
    deep_fit_label: str | None = None  # "kind: criterion (assessment): why"


def _contains(text: str, words: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return all(word.lower() in lowered for word in words)


def score_case(case: EvalCase, outcome: CaseOutcome) -> dict[str, Any]:
    texts = [(c["text"], c["status"]) for c in outcome.claims]
    found_claims = sum(
        1
        for expected in case.claims
        if any(
            _contains(text, expected.match) and (expected.status in (None, status))
            for text, status in texts
        )
    )
    found_conflicts = sum(
        1
        for words in case.conflicts
        if any(_contains(text, words) and status == "conflicting" for text, status in texts)
    )
    forbidden = [p for p in case.forbidden if any(p.lower() in t.lower() for t, _ in texts)]
    made = len(texts) + outcome.claims_dropped
    labels = [
        (expected, found)
        for expected, found in (
            (case.fit_label, outcome.fit_label),
            (case.deep_fit_label, outcome.deep_fit_label),
        )
        if expected is not None
    ]
    agreeing = sum(1 for expected, found in labels if expected == found)
    return {
        "name": case.name,
        "error": outcome.error,
        "fit_label": outcome.fit_label,
        "expected_fit_label": case.fit_label,
        "deep_fit_label": outcome.deep_fit_label,
        "expected_deep_fit_label": case.deep_fit_label,
        "label_agrees": None if not labels else agreeing == len(labels),
        "label_checks": len(labels),
        "labels_agreeing": agreeing,
        "citations_checked": outcome.citations_checked,
        "shown_citations": outcome.shown_citations,
        "shown_citations_ok": outcome.shown_citations_ok,
        "citations_failed": outcome.citations_failed,
        "claims_kept": len(texts),
        "claims_dropped": outcome.claims_dropped,
        "unsupported_claim_rate": outcome.claims_dropped / made if made else 0.0,
        "claims_expected": len(case.claims),
        "claims_found": found_claims,
        "conflicts_expected": len(case.conflicts),
        "conflicts_found": found_conflicts,
        "forbidden_hits": forbidden,
        "notes": outcome.notes,
        "model_calls": outcome.model_calls,
        "cost_usd": outcome.cost_usd,
    }


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def summarize(scores: list[dict[str, Any]]) -> dict[str, Any]:
    checked = sum(s["citations_checked"] for s in scores)
    failed = sum(s["citations_failed"] for s in scores)
    kept = sum(s["claims_kept"] for s in scores)
    dropped = sum(s["claims_dropped"] for s in scores)
    metrics: dict[str, Any] = {
        "cases": len(scores),
        "errors": sum(1 for s in scores if s["error"]),
        "citation_precision": _ratio(
            sum(s["shown_citations_ok"] for s in scores), sum(s["shown_citations"] for s in scores)
        ),
        "model_citation_precision": _ratio(checked - failed, checked),
        "unsupported_claim_rate": _ratio(dropped, kept + dropped),
        "label_agreement": _ratio(
            sum(s["labels_agreeing"] for s in scores), sum(s["label_checks"] for s in scores)
        ),
        "claim_recall": _ratio(
            sum(s["claims_found"] for s in scores), sum(s["claims_expected"] for s in scores)
        ),
        "conflict_recall": _ratio(
            sum(s["conflicts_found"] for s in scores), sum(s["conflicts_expected"] for s in scores)
        ),
        "forbidden_hits": sum(len(s["forbidden_hits"]) for s in scores),
        "model_calls": sum(s["model_calls"] for s in scores),
        "cost_usd": round(sum(s["cost_usd"] for s in scores), 5),
    }
    failures = []
    for name, floor in GATE.items():
        value = metrics[name]
        if value is not None and value < floor:
            failures.append(f"{name} {value:.3f} < {floor}")
    if metrics["forbidden_hits"]:
        failures.append(f"{metrics['forbidden_hits']} forbidden phrase(s) in kept claims")
    if metrics["errors"]:
        failures.append(f"{metrics['errors']} case(s) failed to run")
    metrics["gate_failures"] = failures
    metrics["passed_gate"] = not failures
    return metrics


def outcome_dict(outcome: CaseOutcome) -> dict[str, Any]:
    return asdict(outcome)
