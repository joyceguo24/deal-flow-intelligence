import uuid

import pytest

from app.schemas.llm import CitationOut, ClaimOut
from app.validation.grounding import (
    GroundingReport,
    SourceRecord,
    evidence_status,
    ground_claim,
    ground_claims,
)
from app.validation.numbers import Quantity, quantities, unsupported_numbers

DECK = SourceRecord(
    id=uuid.uuid4(),
    text="Acme Robotics\n\nWe reached $2.0M ARR in March 2026.\n\n42 paying customers",
    founder_material=True,
    page_starts=(0, 15, 51),
)
NEWS = SourceRecord(
    id=uuid.uuid4(),
    text="Acme Robotics, which says it has about $2 million in annual recurring revenue, ...",
    founder_material=False,
    url="https://www.technews.example/acme",
)
REGISTRY = SourceRecord(
    id=uuid.uuid4(),
    text="Acme Robotics raised a $4M seed round in 2025.",
    founder_material=False,
    url="https://registry.example/acme",
)
SOURCES = {"D1": DECK, "S1": NEWS, "S2": REGISTRY}


def claim(text, *cites, claim_type="financial", value=None, nothing_found=False):
    return ClaimOut(
        text=text,
        claim_type=claim_type,
        normalized_value=value,
        citations=[CitationOut(source=s, quote=q, stance=st) for s, q, st in cites],
        nothing_found=nothing_found,
    )


# --- numbers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [("$2M", "$2,000,000"), ("$2.0 million", "2000000"), ("4.5k", "4,500"), ("40%", "40 percent")],
)
def test_the_same_number_in_different_forms_matches(a, b):
    assert quantities(a)[0].same_as(quantities(b)[0])


def test_a_percentage_is_not_a_count():
    assert not Quantity(40, percent=True).same_as(Quantity(40, percent=False))


def test_digits_inside_words_are_not_numbers():
    assert quantities("B2B SaaS for Q3") == []


def test_unsupported_numbers_lists_what_no_quote_contains():
    missing = unsupported_numbers("ARR grew 4x to $2M", ["We reached $2.0M ARR"])
    assert [q.value for q in missing] == [4.0]


# --- citations and status ------------------------------------------------------------------


def test_a_verified_deck_quote_is_founder_reported_with_its_page():
    report = GroundingReport()
    result = ground_claim(
        claim("ARR is $2.0M.", ("D1", "We reached $2.0M ARR", "supports"), value="$2,000,000 ARR"),
        SOURCES,
        report,
    )
    assert result is not None
    assert result.status == "founder_reported"
    assert result.high_stakes
    (citation,) = result.citations
    assert citation.page == 2
    assert DECK.text[citation.char_start : citation.char_end] == "We reached $2.0M ARR"


def test_deck_and_an_independent_source_corroborate():
    report = GroundingReport()
    result = ground_claim(
        claim(
            "ARR is about $2M.",
            ("D1", "We reached $2.0M ARR", "supports"),
            ("S1", "about $2 million in annual recurring revenue", "supports"),
        ),
        SOURCES,
        report,
    )
    assert result is not None and result.status == "corroborated"


def test_a_contradicting_source_makes_the_claim_conflicting():
    result = ground_claim(
        claim(
            "The deck reports $2.0M ARR; a registry shows a $4M seed round.",
            ("D1", "We reached $2.0M ARR", "supports"),
            ("S2", "raised a $4M seed round", "contradicts"),
        ),
        SOURCES,
        GroundingReport(),
    )
    assert result is not None and result.status == "conflicting"


def test_one_independent_source_alone_is_single_source():
    result = ground_claim(
        claim("Acme raised a $4M seed.", ("S2", "raised a $4M seed round", "supports")),
        SOURCES,
        GroundingReport(),
    )
    assert result is not None and result.status == "single_source"


def test_a_paraphrased_quote_is_removed_and_the_claim_dropped():
    report = GroundingReport()
    result = ground_claim(
        claim("ARR is $2M.", ("D1", "Our revenue run-rate is two million", "supports")),
        SOURCES,
        report,
    )
    assert result is None
    assert report.citations_failed == 1
    assert "quote not found" in report.dropped[0]["reason"]


def test_an_invented_source_key_cannot_pass():
    report = GroundingReport()
    assert (
        ground_claim(
            claim("ARR is $2M.", ("S9", "We reached $2.0M ARR", "supports")), SOURCES, report
        )
        is None
    )
    assert "was not in the material" in report.dropped[0]["reason"]


def test_a_number_that_is_in_no_quote_drops_the_claim():
    report = GroundingReport()
    result = ground_claim(
        claim("ARR is $3M.", ("D1", "We reached $2.0M ARR", "supports")), SOURCES, report
    )
    assert result is None
    assert "number" in report.dropped[0]["reason"]


def test_a_computed_number_is_not_allowed():
    result = ground_claim(
        claim("ARR grew 4x.", ("D1", "We reached $2.0M ARR", "supports")),
        SOURCES,
        GroundingReport(),
    )
    assert result is None


def test_nothing_found_is_shown_as_unverified():
    result = ground_claim(
        claim("No independent data on revenue was found.", nothing_found=True),
        SOURCES,
        GroundingReport(),
    )
    assert result is not None and result.status == "unverified" and result.citations == ()


def test_a_claim_without_citations_is_dropped():
    report = GroundingReport()
    assert ground_claim(claim("Great team.", claim_type="team"), SOURCES, report) is None
    assert report.dropped[0]["reason"] == "no citation"


def test_ground_claims_keeps_the_good_and_reports_the_rest():
    report = GroundingReport()
    kept = ground_claims(
        [
            claim(
                "42 customers.", ("D1", "42 paying customers", "supports"), claim_type="traction"
            ),
            claim("Huge market.", claim_type="market"),
        ],
        SOURCES,
        report,
    )
    assert [c.text for c in kept] == ["42 customers."]
    assert not kept[0].high_stakes
    assert len(report.failure_notes()) == 1


def test_evidence_status_edges():
    assert evidence_status([], [], nothing_found=False) is None
    assert evidence_status([DECK, DECK], [], nothing_found=False) == "founder_reported"
    assert evidence_status([NEWS, NEWS], [], nothing_found=False) == "single_source"
    assert evidence_status([], [NEWS], nothing_found=False) == "conflicting"
