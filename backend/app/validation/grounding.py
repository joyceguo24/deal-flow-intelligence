"""Grounding: every claim shown to a partner is traceable to a quoted source.

The checks are deterministic and run on every claim:
1. The cited source key must be one this deal's material offered (a deal source or a
   public one). A key the model invented, or another firm's source, cannot pass.
2. The quote must appear in that source's stored text (app/validation/quotes.py, which
   tolerates typography and nothing else). Offsets are computed here, never taken from the
   model.
3. Every number in the claim must appear in one of its verified quotes, after unit
   normalization. The model may not compute new numbers (growth rates, multiples).

A citation that fails is removed. A claim left with no evidence is dropped, never shown,
unless it is an explicit "nothing was found" statement.

Status comes from the evidence, not from what the model says about itself:
- conflicting:       at least one verified quote contradicts the claim;
- corroborated:      two or more independent origins support it, at least one of them not
                     the founder's own material;
- founder_reported:  only the founder's material supports it;
- single_source:     exactly one independent (non-founder) origin supports it;
- unverified:        nothing was found, and the claim says so.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.parsing.decks import page_of
from app.schemas.llm import CitationOut, ClaimOut
from app.validation.numbers import unsupported_numbers
from app.validation.quotes import locate

HIGH_STAKES_TYPES = frozenset({"financial", "team", "legal"})
MAX_CLAIM_CHARS = 600
MAX_QUOTE_CHARS = 600


@dataclass(frozen=True)
class SourceRecord:
    """What the checks need to know about a source the model was shown."""

    id: object  # uuid.UUID
    text: str
    founder_material: bool
    url: str | None = None
    page_starts: tuple[int, ...] = ()
    company_domain: str | None = None

    @property
    def origin(self) -> str:
        """Sources from one origin are not independent of each other. The company's own
        website speaks for the founder, just as its deck does."""
        if self.founder_material:
            return "founder"
        host = (urlsplit(self.url).hostname or "").lower() if self.url else ""
        host = host.removeprefix("www.")
        domain = (self.company_domain or "").lower()
        if domain and (host == domain or host.endswith("." + domain)):
            return "founder"
        return f"web:{host}" if host else f"source:{self.id}"


@dataclass(frozen=True)
class VerifiedCitation:
    source_id: object
    stance: str
    quote: str  # the stored text between the offsets, not the model's copy
    char_start: int
    char_end: int
    page: int | None
    repaired: bool


@dataclass(frozen=True)
class VerifiedClaim:
    text: str
    claim_type: str
    normalized_value: str | None
    status: str
    high_stakes: bool
    citations: tuple[VerifiedCitation, ...]


@dataclass
class GroundingReport:
    kept: list[VerifiedClaim] = field(default_factory=list)
    dropped: list[dict[str, str]] = field(default_factory=list)
    citations_checked: int = 0
    citations_failed: int = 0

    def failure_notes(self) -> list[str]:
        return [f"{d['claim'][:120]}: {d['reason']}" for d in self.dropped]


def verify_citation(
    citation: CitationOut, sources: Mapping[str, SourceRecord]
) -> VerifiedCitation | str:
    source = sources.get(citation.source.strip().upper())
    if source is None:
        return f"source key {citation.source[:20]!r} was not in the material"
    span = locate(source.text, citation.quote[:MAX_QUOTE_CHARS])
    if span is None:
        return f"quote not found in {citation.source[:20]}"
    return VerifiedCitation(
        source_id=source.id,
        stance=citation.stance,
        quote=span.of(source.text),
        char_start=span.start,
        char_end=span.end,
        page=page_of(list(source.page_starts), span.start) if source.page_starts else None,
        repaired=span.repaired,
    )


def evidence_status(
    supports: list[SourceRecord], contradicts: list[SourceRecord], nothing_found: bool
) -> str | None:
    """The claim's status from its verified evidence, or None if it cannot be shown."""
    if contradicts:
        return "conflicting"
    if not supports:
        return "unverified" if nothing_found else None
    origins = {source.origin for source in supports}
    independent = origins - {"founder"}
    if len(origins) >= 2 and independent:
        return "corroborated"
    if not independent:
        return "founder_reported"
    return "single_source"


def ground_claim(
    claim: ClaimOut, sources: Mapping[str, SourceRecord], report: GroundingReport
) -> VerifiedClaim | None:
    text = " ".join(claim.text.split())[:MAX_CLAIM_CHARS]
    verified: list[tuple[VerifiedCitation, SourceRecord]] = []
    problems: list[str] = []
    for citation in claim.citations:
        report.citations_checked += 1
        outcome = verify_citation(citation, sources)
        if isinstance(outcome, str):
            report.citations_failed += 1
            problems.append(outcome)
            continue
        verified.append((outcome, sources[citation.source.strip().upper()]))

    # Every number must be in a verified quote; with no verified quote, no number may stand.
    checked_text = f"{text} {claim.normalized_value or ''}"
    if unsupported_numbers(checked_text, [c.quote for c, _ in verified]):
        reason = "a number in the claim is in no quote"
        if not verified and problems:
            reason = "; ".join(problems)
        report.dropped.append({"claim": text, "reason": reason})
        return None

    status = evidence_status(
        [s for c, s in verified if c.stance == "supports"],
        [s for c, s in verified if c.stance == "contradicts"],
        claim.nothing_found and not verified,
    )
    if status is None:
        reason = "; ".join(problems) or "no citation"
        report.dropped.append({"claim": text, "reason": reason})
        return None
    return VerifiedClaim(
        text=text,
        claim_type=claim.claim_type,
        normalized_value=(claim.normalized_value or None),
        status=status,
        high_stakes=claim.claim_type in HIGH_STAKES_TYPES,
        citations=tuple(c for c, _ in verified),
    )


def ground_claims(
    claims: list[ClaimOut], sources: Mapping[str, SourceRecord], report: GroundingReport
) -> list[VerifiedClaim]:
    kept = []
    for claim in claims:
        result = ground_claim(claim, sources, report)
        if result is not None:
            kept.append(result)
            report.kept.append(result)
    return kept
