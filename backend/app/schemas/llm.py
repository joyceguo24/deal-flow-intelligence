"""What each model call must return. Free text is never parsed afterwards: every claim
comes with its type, a normalized value and citations made of a source key plus an exact
quote, and code checks each of them (app/validation/grounding.py)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ClaimType = Literal[
    "financial", "traction", "team", "market", "product", "competition", "legal", "other"
]
FitLabel = Literal["prioritize", "consider", "pass"]
Stance = Literal["supports", "contradicts"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CitationOut(Strict):
    source: str = Field(description="A source key from the material, such as D1 or S3")
    quote: str = Field(description="Exact words copied from that source")
    stance: Stance = "supports"


class ClaimOut(Strict):
    text: str = Field(description="One factual statement, neutral in tone")
    claim_type: ClaimType
    normalized_value: str | None = Field(
        default=None, description="The value in a standard form, e.g. '$2,000,000 ARR'"
    )
    citations: list[CitationOut]
    nothing_found: bool = Field(
        default=False,
        description="True only for a statement that something could not be found",
    )


# --- triage --------------------------------------------------------------------------------


class CompanySnapshot(Strict):
    name: str
    website: str | None
    one_liner: str
    stage: str | None
    sector: str | None
    geography: str | None
    round_size_usd: int | None


class FitReason(Strict):
    criterion: str = Field(description="The thesis criterion this reason is about")
    assessment: Literal["meets", "misses", "unclear"]
    explanation: str
    citations: list[CitationOut]


class TriageOut(Strict):
    company: CompanySnapshot
    key_facts: list[ClaimOut]
    fit_label: FitLabel
    fit_reasons: list[FitReason]
    red_flags: list[str]


# --- deep memo -------------------------------------------------------------------------------


class SectionOut(Strict):
    key: str = Field(description="The template section key")
    summary: str = Field(description="Two to four neutral sentences; no new facts")
    claims: list[ClaimOut]


class FounderQuestionOut(Strict):
    question: str
    about: str = Field(description="What the question is about, in a few words")


class MemoOut(Strict):
    sections: list[SectionOut]
    founder_questions: list[FounderQuestionOut]
    fit_label: FitLabel
    fit_rationale: str


# --- reviewer ----------------------------------------------------------------------------------


class ReviewVerdict(Strict):
    claim: str = Field(description="The claim key, such as C4")
    supported: bool
    reason: str


class ReviewOut(Strict):
    verdicts: list[ReviewVerdict]
