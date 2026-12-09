"""Rendering firm configuration for prompts, and saving verified claims as checkpoints."""

import uuid
from typing import Any

from app.research.material import as_field
from app.validation.grounding import VerifiedCitation, VerifiedClaim


def _money(value: int) -> str:
    return f"${value:,}"


def render_thesis(criteria: dict[str, Any]) -> str:
    size = criteria.get("check_size") or {}
    lines = [
        f"Summary: {as_field(str(criteria.get('summary', '')))}",
        f"Stages: {', '.join(criteria.get('stages') or [])}",
        f"Sectors: {'; '.join(as_field(s) for s in criteria.get('sectors') or [])}",
        f"Geographies: {'; '.join(as_field(g) for g in criteria.get('geographies') or [])}",
        f"Check size: {_money(int(size.get('min_usd', 0)))}"
        f" to {_money(int(size.get('max_usd', 0)))}",
    ]
    for title, key in (("Must-haves", "must_haves"), ("Deal-breakers", "deal_breakers")):
        items = criteria.get(key) or []
        if items:
            lines.append(f"{title}:")
            lines.extend(f"- {as_field(item)}" for item in items)
    return "\n".join(lines)


def render_template(sections: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- key: {s['key']} | title: {as_field(s['title'])} | covers: {as_field(s['guidance'])}"
        for s in sections
    )


def citation_to_dict(citation: VerifiedCitation) -> dict[str, Any]:
    return {
        "source_id": str(citation.source_id),
        "stance": citation.stance,
        "quote": citation.quote,
        "char_start": citation.char_start,
        "char_end": citation.char_end,
        "page": citation.page,
        "repaired": citation.repaired,
    }


def claim_to_dict(claim: VerifiedClaim, section: str) -> dict[str, Any]:
    return {
        "section": section,
        "text": claim.text,
        "claim_type": claim.claim_type,
        "normalized_value": claim.normalized_value,
        "status": claim.status,
        "high_stakes": claim.high_stakes,
        "citations": [citation_to_dict(c) for c in claim.citations],
    }


def claim_from_dict(data: dict[str, Any]) -> tuple[str, VerifiedClaim]:
    citations = tuple(
        VerifiedCitation(
            source_id=uuid.UUID(c["source_id"]),
            stance=c["stance"],
            quote=c["quote"],
            char_start=int(c["char_start"]),
            char_end=int(c["char_end"]),
            page=c.get("page"),
            repaired=bool(c.get("repaired")),
        )
        for c in data.get("citations", [])
    )
    return data["section"], VerifiedClaim(
        text=data["text"],
        claim_type=data["claim_type"],
        normalized_value=data.get("normalized_value"),
        status=data["status"],
        high_stakes=bool(data.get("high_stakes")),
        citations=citations,
    )


def verified_quotes(*groups: list[dict[str, Any]]) -> list[str]:
    """The quotes of every citation in rendered claims or fit reasons."""
    return [c["quote"] for group in groups for row in group for c in row.get("citations", [])]
