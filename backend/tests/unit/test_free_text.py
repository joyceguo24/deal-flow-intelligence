"""Free text the model writes around claims may only state numbers that verified quotes hold."""

from app.validation.free_text import FreeTextCheck

QUOTES = ["We have $2.0M ARR as of March 2026.", "42 paying customers"]


def test_sentences_with_unsupported_numbers_are_removed():
    check = FreeTextCheck(QUOTES)
    text = "ARR is $2M. Growth is 300% a year. The team is strong."
    assert check.text(text) == "ARR is $2M. The team is strong."
    assert check.removed == 1


def test_text_without_numbers_is_kept_whole():
    check = FreeTextCheck(QUOTES)
    assert check.text("Strong founders. Clear market.") == "Strong founders. Clear market."
    assert check.removed == 0


def test_decimal_points_do_not_split_sentences():
    check = FreeTextCheck(QUOTES)
    assert check.text("Revenue reached $2.0M with 42 customers.") == (
        "Revenue reached $2.0M with 42 customers."
    )


def test_an_unsupported_amount_is_cleared():
    check = FreeTextCheck(QUOTES)
    assert check.amount(2_000_000) == 2_000_000
    assert check.amount(5_000_000) is None
    assert check.amount(None) is None
    assert check.removed == 1


def test_extra_text_counts_as_support():
    check = FreeTextCheck(QUOTES, extra=["Check size $1M to $3M."])
    assert check.text("Within the $1M to $3M check size.") == "Within the $1M to $3M check size."


def test_labels_with_incidental_digits_survive():
    check = FreeTextCheck(QUOTES)
    assert check.label("3D printing software for factories") == "3D printing software for factories"
    assert check.label("24/7 AI support agent") == "24/7 AI support agent"
    assert check.label("Raising $9M for 3D printing") is None
    assert check.label("") is None
    assert check.label(None) is None
