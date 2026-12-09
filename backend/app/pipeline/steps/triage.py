"""Triage (every deck): one structured call on the deal's own documents plus the thesis.

A fixed, single call rather than an agent: predictable cost (cents per deck) and latency
(minutes on Demo Day). Every key fact and every fit reason is grounded before it is kept.
"""

from typing import Any

from app.db import session_scope
from app.llm import prompts
from app.pipeline.context import RunContext, StepFailed
from app.pipeline.material import build_material, deal_sources, source_records
from app.pipeline.render import citation_to_dict, claim_to_dict, render_thesis, verified_quotes
from app.schemas.llm import FitReason, TriageOut
from app.services.firms import thesis_version
from app.validation.free_text import FreeTextCheck
from app.validation.grounding import (
    GroundingReport,
    SourceRecord,
    ground_claims,
    verify_citation,
)

PROMPT = "triage"
MATERIAL_BUDGET = 60_000
SNAPSHOT_SECTION = "snapshot"
UNSUPPORTED_NOTE = " (no supporting quote was found)"


def ground_reason(
    reason: FitReason, sources: dict[str, SourceRecord], report: GroundingReport
) -> dict[str, Any]:
    """Keep the reason; keep only its verified citations. A reason that claims the company
    meets or misses a criterion but has lost all its quotes becomes 'unclear'."""
    verified = []
    for citation in reason.citations:
        report.citations_checked += 1
        outcome = verify_citation(citation, sources)
        if isinstance(outcome, str):
            report.citations_failed += 1
        else:
            verified.append(citation_to_dict(outcome))
    assessment, explanation = reason.assessment, " ".join(reason.explanation.split())[:600]
    if reason.citations and not verified and assessment != "unclear":
        assessment, explanation = "unclear", explanation + UNSUPPORTED_NOTE
    return {
        "criterion": reason.criterion[:200],
        "assessment": assessment,
        "explanation": explanation,
        "citations": verified,
    }


def _snapshot(out: TriageOut, check: FreeTextCheck) -> dict[str, Any]:
    company = out.company
    return {
        **company.model_dump(),
        "one_liner": check.label(company.one_liner) or "",
        "stage": check.label(company.stage),
        "sector": check.label(company.sector),
        "geography": check.label(company.geography),
        "round_size_usd": check.amount(company.round_size_usd),
    }


class TriageStep:
    name = "triage"

    def run(self, ctx: RunContext) -> dict[str, Any]:
        with session_scope(ctx.session_factory) as db:
            thesis = thesis_version(db, ctx.firm_id, ctx.thesis_version or 0)
            if thesis is None:
                raise StepFailed("The thesis version this run was queued with is missing.")
            material = build_material(deal_sources(db, ctx.deal_id), char_budget=MATERIAL_BUDGET)
            sources = source_records(db, material.key_map(), ctx.company_id)
            criteria = dict(thesis.criteria)
        if not material.keys:
            raise StepFailed("The deal has no readable documents.")
        prompt = prompts.render(
            PROMPT,
            thesis=render_thesis(criteria),
            thesis_version=str(ctx.thesis_version),
            material=material.text,
        )
        out = ctx.llm.structured(
            stage=PROMPT, unit_key=str(ctx.deal_id), prompt=prompt, schema=TriageOut
        )
        report = GroundingReport()
        claims = [
            claim_to_dict(c, SNAPSHOT_SECTION)
            for c in ground_claims(out.key_facts, sources, report)
        ]
        grounded = [ground_reason(r, sources, report) for r in out.fit_reasons]
        # The thesis is the firm's own text, so its numbers (check size) may be repeated.
        check = FreeTextCheck(verified_quotes(claims, grounded), extra=[render_thesis(criteria)])
        reasons = [{**r, "explanation": check.text(r["explanation"])} for r in grounded]
        red_flags = [check.text(flag)[:300] for flag in out.red_flags[:10]]
        return {
            "company": _snapshot(out, check),
            "claims": claims,
            "fit_label": out.fit_label,
            "fit_reasons": reasons,
            "red_flags": [flag for flag in red_flags if flag],
            "key_map": material.key_map(),
            "grounding": {
                "citations_checked": report.citations_checked,
                "citations_failed": report.citations_failed,
                "dropped": report.dropped,
                "free_text_removed": check.removed,
            },
            "material_truncated": material.truncated,
        }
