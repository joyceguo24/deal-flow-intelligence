"""Synthesize (deep tier): draft the memo in the firm's template and thesis version.

The model sees the deal's own documents and the research facts (each under the key of the
source it came from) and must cite those keys with exact quotes. The key map is saved with
the output, so the verify step checks against exactly what the model saw.
"""

from typing import Any

from app.db import session_scope
from app.llm import prompts
from app.pipeline.context import RunContext, StepFailed
from app.pipeline.material import build_material, deal_sources, research_facts
from app.pipeline.render import render_template, render_thesis
from app.research.material import as_data, as_field
from app.schemas.llm import MemoOut
from app.services.firms import template_version, thesis_version

PROMPT = "synthesize"
MATERIAL_BUDGET = 60_000


def _research_notes(ctx: RunContext) -> str:
    research = ctx.output_of("research") or {}
    lines = [f"Conflict noted: {as_field(c)}" for c in research.get("conflicts") or []]
    lines += [f"Unknown: {as_field(u)}" for u in research.get("unknowns") or []]
    return as_data("\n".join(lines)) or "(none)"


class SynthesizeStep:
    name = "synthesize"

    def run(self, ctx: RunContext) -> dict[str, Any]:
        with session_scope(ctx.session_factory) as db:
            thesis = thesis_version(db, ctx.firm_id, ctx.thesis_version or 0)
            template = template_version(db, ctx.firm_id, ctx.template_version or 0)
            if thesis is None or template is None:
                raise StepFailed("The thesis or template version of this run is missing.")
            material = build_material(deal_sources(db, ctx.deal_id), char_budget=MATERIAL_BUDGET)
            facts_text, keys = research_facts(db, ctx.deal_id, ctx.company_id, material.keys)
            criteria, sections = dict(thesis.criteria), list(template.sections)
        prompt = prompts.render(
            PROMPT,
            thesis=render_thesis(criteria),
            thesis_version=str(ctx.thesis_version),
            template=render_template(sections),
            template_version=str(ctx.template_version),
            material=material.text,
            facts=facts_text,
            research_notes=_research_notes(ctx),
        )
        out = ctx.llm.structured(
            stage=PROMPT, unit_key=str(ctx.deal_id), prompt=prompt, schema=MemoOut
        )
        return {
            "memo": out.model_dump(),
            "key_map": {key: str(source_id) for key, source_id in keys.items()},
            "template": sections,
        }
