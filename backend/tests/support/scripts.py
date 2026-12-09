"""Scripted model answers for the invented Acme Robotics deck. Hand-written, not
recordings: they show that the code around the model works, not how well a model does."""

from typing import Any

from app.llm.client import ProviderRequest
from app.llm.fake_client import FakeReply

ARR_QUOTE = "We reached $2.0M ARR in March 2026"
CUSTOMERS_QUOTE = "42 paying customers"
CEO_QUOTE = "Dana Whitfield, CEO: previously VP Operations at Corvin Logistics"
ROUND_QUOTE = "Raising a $4M seed round"
LOCATION_QUOTE = "Based in Toronto, Canada."


def cite(quote: str, source: str = "D1", stance: str = "supports") -> dict[str, str]:
    return {"source": source, "quote": quote, "stance": stance}


def triage_answer(label: str = "prioritize", *, bad_quote: bool = False) -> dict[str, Any]:
    return {
        "company": {
            "name": "Acme Robotics",
            "website": "acme-robotics.example",
            "one_liner": "Warehouse picking robots for mid-size retailers.",
            "stage": "seed",
            "sector": "B2B robotics",
            "geography": "Canada",
            "round_size_usd": 4_000_000,
        },
        "key_facts": [
            {
                "text": "The company reports $2.0M ARR in March 2026.",
                "claim_type": "financial",
                "normalized_value": "$2,000,000 ARR",
                "citations": [cite(ARR_QUOTE)],
                "nothing_found": False,
            },
            {
                "text": "The company reports 42 paying customers.",
                "claim_type": "traction",
                "normalized_value": "42 customers",
                "citations": [cite(CUSTOMERS_QUOTE)],
                "nothing_found": False,
            },
            {
                "text": "The company has 400 enterprise logos.",
                "claim_type": "traction",
                "normalized_value": None,
                "citations": [cite("400 enterprise logos" if bad_quote else CUSTOMERS_QUOTE)],
                "nothing_found": False,
            },
        ],
        "fit_label": label,
        "fit_reasons": [
            {
                "criterion": "Stage",
                "assessment": "meets",
                "explanation": "Raising a seed round.",
                "citations": [cite(ROUND_QUOTE)],
            },
            {
                "criterion": "Geography",
                "assessment": "meets",
                "explanation": "Based in Canada.",
                "citations": [cite("Headquartered in Toronto")],
            },
        ],
        "red_flags": [],
    }


def memo_answer() -> dict[str, Any]:
    def section(key: str, claims: list[dict[str, Any]]) -> dict[str, Any]:
        return {"key": key, "summary": f"Summary of {key}.", "claims": claims}

    claim = {
        "text": "The company reports $2.0M ARR; a news report says it raised a $4M seed.",
        "claim_type": "financial",
        "normalized_value": "$2,000,000 ARR",
        "citations": [cite(ARR_QUOTE), cite("raised a $4M seed round", "S1", "contradicts")],
        "nothing_found": False,
    }
    return {
        "sections": [
            section(
                "overview",
                [
                    {
                        "text": "Acme is based in Toronto.",
                        "claim_type": "other",
                        "normalized_value": None,
                        "citations": [cite(LOCATION_QUOTE)],
                        "nothing_found": False,
                    }
                ],
            ),
            section(
                "team",
                [
                    {
                        "text": "The CEO was previously VP Operations at Corvin Logistics.",
                        "claim_type": "team",
                        "normalized_value": None,
                        "citations": [cite(CEO_QUOTE)],
                        "nothing_found": False,
                    }
                ],
            ),
            section(
                "traction",
                [
                    claim,
                    {
                        "text": "No independent data on retention was found.",
                        "claim_type": "traction",
                        "normalized_value": None,
                        "citations": [],
                        "nothing_found": True,
                    },
                ],
            ),
            section(
                "market",
                [
                    {
                        "text": "The market is worth $90B.",
                        "claim_type": "market",
                        "normalized_value": None,
                        "citations": [cite("a $90B market")],
                        "nothing_found": False,
                    }
                ],
            ),
        ],
        "founder_questions": [{"question": "How do you define ARR?", "about": "revenue"}],
        "fit_label": "prioritize",
        "fit_rationale": "Inside the thesis on stage and sector.",
    }


def research_steps(request: ProviderRequest) -> FakeReply:
    """Search, read, record one fact, finish."""
    turn = sum(1 for m in request.messages if m.get("role") == "assistant")
    if turn == 0:
        return FakeReply(tool_calls=({"name": "search_sources", "input": {"query": "ARR"}},))
    if turn == 1:
        return FakeReply(tool_calls=({"name": "read_passage", "input": {"passage": "P1"}},))
    if turn == 2:
        return FakeReply(
            tool_calls=(
                {
                    "name": "record_fact",
                    "input": {
                        "field": "arr",
                        "value": "$2.0M",
                        "passage": "P1",
                        "quote": ARR_QUOTE,
                    },
                },
            )
        )
    return FakeReply(
        tool_calls=(
            {
                "name": "finish",
                "input": {
                    "summary": "ARR confirmed in the deck only.",
                    "conflicts": [],
                    "unknowns": ["retention"],
                },
            },
        )
    )


def acme_script(
    label: str = "prioritize", *, bad_quote: bool = False, reviewer_rejects: bool = False
):
    def script(request: ProviderRequest) -> FakeReply | None:
        if request.prompt_name == "triage":
            return FakeReply(data=triage_answer(label, bad_quote=bad_quote))
        if request.prompt_name == "research":
            return research_steps(request)
        if request.prompt_name == "synthesize":
            return FakeReply(data=memo_answer())
        if request.prompt_name == "review":
            return FakeReply(
                data={
                    "verdicts": [
                        {"claim": "C1", "supported": not reviewer_rejects, "reason": "checked"},
                    ]
                }
            )
        return None

    return script
