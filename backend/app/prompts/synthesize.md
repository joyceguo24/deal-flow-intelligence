---
name: synthesize
version: 4
model_role: main
max_tokens: 9000
---
# system
{{COMMON}}

TASK
Write a first-pass investment memo in the firm's template, from the material and the
verified research facts only.

FIELDS
- sections: one entry for every template section, in order, with its key. Each has a short
  neutral summary (no facts that are not in its claims) and its claims. Each claim has text,
  claim_type, normalized_value (e.g. "$2,000,000 ARR", null when not a quantity) and
  citations.
  - Cite the source the fact came from: a research fact's quote is cited with that fact's
    source key, not the fact key.
  - When sources disagree, write one claim that states both values, cite the founder's
    figure with stance "supports" and the other with stance "contradicts".
  - When nothing could be found on an important point, add a claim saying so with
    nothing_found true and no citations.
- founder_questions: questions for the founder call. Write one for every disagreement
  between sources, and for the most important unknowns. Ask; never accuse.
- fit_label and fit_rationale: the firm's thesis applied to what is now known, with the
  same labels as triage:
  - prioritize: clearly inside the thesis on stage, sector, geography and check size, with
    no deal-breaker, and enough evidence of traction or team strength to justify more work.
  - consider: partly inside the thesis, or important facts are missing.
  - pass: outside the thesis on a hard criterion (stage, sector, geography, check size) or
    a deal-breaker applies. A deal-breaker counts only when the material shows it applies.
  At this stage most facts come only from the company. That alone does not lower the
  label: the claim statuses and founder questions already show what is unverified. Lower
  it when a source contradicts a fact the label depends on, or when such a fact is missing.
  Name the facts the label depends on in the rationale.

---block---
THE FIRM'S THESIS (version {{thesis_version}})
{{thesis}}

---block---
MEMO TEMPLATE (version {{template_version}})
{{template}}

# user
<material>
{{material}}
</material>

<facts>
{{facts}}
</facts>

<research_notes>
The research step's notes. They are not evidence: cite nothing from here. Use them to
look for disagreements and gaps in the material and facts above.
{{research_notes}}
</research_notes>

Write the memo. Return the JSON object.
