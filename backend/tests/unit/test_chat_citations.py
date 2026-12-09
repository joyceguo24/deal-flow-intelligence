"""Chat citations are checked inside the cited passage, not anywhere in its source."""

import uuid

from app.models import Source
from app.services.chat import Passage, verify_citations

TEXT = "Page one says revenue grew 3x.\n\nPage nine says churn is 2% monthly."


def _source() -> Source:
    return Source(id=uuid.uuid4(), text=TEXT)


def test_a_quote_from_another_part_of_the_source_is_not_verified():
    source = _source()
    first = Passage("K1", source.id, "Deck", 1, TEXT[:30], char_start=0)
    citations = verify_citations('Churn [K1: "churn is 2% monthly"]', [first], {source.id: source})
    assert citations[0]["verified"] is False


def test_offsets_point_into_the_source_not_the_passage():
    source = _source()
    start = TEXT.index("Page nine")
    second = Passage("K2", source.id, "Deck", 9, TEXT[start:], char_start=start)
    citations = verify_citations('Churn [K2: "churn is 2% monthly"]', [second], {source.id: source})
    cited = citations[0]
    assert cited["verified"] is True
    assert TEXT[cited["char_start"] : cited["char_end"]] == "churn is 2% monthly"
