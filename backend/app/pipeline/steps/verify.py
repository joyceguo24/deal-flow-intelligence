"""Verify (deep tier): deterministic checks on every claim, then a reviewer model on the
high-stakes ones only (financial, team, legal), which keeps the extra cost small.

Deterministic first, because it is cheap and exact (app/validation/grounding.py). The
reviewer reads each high-stakes claim with its verified quotes and says whether the quotes
support it as written; a claim it rejects is dropped. Every disagreement between sources
becomes a question for the founder.
"""

from typing import Any

from app.db import session_scope
from app.llm import prompts
from app.pipeline.context import RunContext
from app.pipeline.material import source_records
from app.pipeline.render import claim_to_dict, render_thesis, verified_quotes
from app.research.material import as_field
from app.schemas.llm import MemoOut, ReviewOut
from app.services.firms import thesis_version
from app.validation.free_text import FreeTextCheck
from app.validation.grounding import GroundingReport, VerifiedClaim, ground_claims

PROMPT = "review"
CONFLICT_QUESTION = "The sources differ here: {claim} Could you walk us through it?"
RESEARCH_CONFLICT_QUESTION = "Our research found differing information: {note} Can you clarify?"


def _review(
    ctx: RunContext, claims: list[tuple[str, VerifiedClaim]]
) -> dict[int, tuple[bool, str]]:
    """Reviewer verdicts by index into `claims`, for the high-stakes claims."""
    keyed = [(i, c) for i, (_, c) in enumerate(claims) if c.high_stakes]
    if not keyed or not ctx.config.get("reviewer_enabled", True):
        return {}
    lines = []
    for number, (_, claim) in enumerate(keyed, start=1):
        quotes = "\n".join(f"  {c.stance}: {as_field(c.quote)}" for c in claim.citations)
        lines.append(f"C{number} | {as_field(claim.text)}\n{quotes}")
    prompt = prompts.render(PROMPT, claims="\n".join(lines))
    out = ctx.llm.structured(
        stage=PROMPT, unit_key=str(ctx.deal_id), prompt=prompt, schema=ReviewOut
    )
    verdicts: dict[int, tuple[bool, str]] = {}
    for verdict in out.verdicts:
        key = verdict.claim.strip().upper()
        if key.startswith("C") and key[1:].isdigit() and 1 <= int(key[1:]) <= len(keyed):
            verdicts[keyed[int(key[1:]) - 1][0]] = (verdict.supported, verdict.reason[:300])
    return verdicts


class VerifyStep:
    name = "verify"

    def run(self, ctx: RunContext) -> dict[str, Any]:
        drafted = ctx.output_of("synthesize")
        memo = MemoOut.model_validate(drafted["memo"])
        template = drafted.get("template") or []
        with session_scope(ctx.session_factory) as db:
            sources = source_records(db, drafted.get("key_map") or {}, ctx.company_id)
            thesis = thesis_version(db, ctx.firm_id, ctx.thesis_version or 0)
            thesis_text = render_thesis(dict(thesis.criteria)) if thesis else ""
        report = GroundingReport()
        by_key = {s.key: s for s in memo.sections}
        kept: list[tuple[str, VerifiedClaim]] = []
        sections = []
        for spec in template:
            drafted_section = by_key.get(spec["key"])
            claims = drafted_section.claims if drafted_section else []
            kept.extend((spec["key"], c) for c in ground_claims(claims, sources, report))
            sections.append(
                {
                    "key": spec["key"],
                    "title": spec["title"],
                    "summary": drafted_section.summary if drafted_section else "",
                }
            )

        verdicts = _review(ctx, kept)
        rows, dropped = [], list(report.dropped)
        for index, (section, claim) in enumerate(kept):
            verdict = verdicts.get(index)
            rejected = verdict is not None and not verdict[0]
            # A conflict is shown, never resolved: a reviewer who rejects a conflicting claim
            # is often reacting to the disagreement itself, so the claim stays, marked.
            if verdict is not None and rejected and claim.status != "conflicting":
                dropped.append({"claim": claim.text, "reason": f"reviewer: {verdict[1]}"})
                continue
            row = claim_to_dict(claim, section)
            row["reviewer_verdict"] = (
                None if verdict is None else ("unsupported" if rejected else "supported")
            )
            rows.append(row)

        # Summaries and the rationale may only repeat numbers that the kept claims quote.
        check = FreeTextCheck(verified_quotes(rows), extra=[thesis_text])
        sections = [{**s, "summary": check.text(s["summary"])[:1500]} for s in sections]

        questions = [
            {"question": q.question[:500], "about": q.about[:120], "origin": "model"}
            for q in memo.founder_questions
        ]
        questions += [
            {
                "question": CONFLICT_QUESTION.format(claim=row["text"]),
                "about": "conflicting sources",
                "origin": "conflict",
            }
            for row in rows
            if row["status"] == "conflicting"
        ]
        # Disagreements the research step noticed but the memo did not turn into a claim.
        research = ctx.output_of("research") or {}
        questions += [
            {
                "question": RESEARCH_CONFLICT_QUESTION.format(note=" ".join(note.split())[:300]),
                "about": "research conflict",
                "origin": "conflict",
            }
            for note in research.get("conflicts") or []
        ]
        return {
            "sections": sections,
            "claims": rows,
            "founder_questions": questions[:25],
            "fit_label": memo.fit_label,
            "fit_rationale": check.text(memo.fit_rationale)[:1500],
            "dropped_claims": len(dropped),
            "grounding": {
                "citations_checked": report.citations_checked,
                "citations_failed": report.citations_failed,
                "dropped": dropped,
                "reviewed": len(verdicts),
                "free_text_removed": check.removed,
            },
        }
