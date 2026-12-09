"""The quote locator: tolerant of typography, and of nothing else."""

from app.validation.quotes import locate

LINE = "I said Friday if the “county check” cleared. It didn’t clear — so it’s Monday."


def test_exact_quote():
    span = locate(LINE, "I said Friday")

    assert (span.start, span.end, span.repaired) == (0, 13, False)
    assert span.of(LINE) == "I said Friday"


def test_straight_quotes_match_curly_text_and_the_original_is_stored():
    span = locate(LINE, 'if the "county check" cleared')

    assert span.repaired is False
    assert span.of(LINE) == "if the “county check” cleared"


def test_dash_and_apostrophe_variants():
    span = locate(LINE, "It didn't clear - so it's Monday")

    assert span is not None
    assert span.of(LINE) == "It didn’t clear — so it’s Monday"


def test_ellipsis_character_versus_three_dots():
    text = "We told ourselves it was an accident… and we slept."

    assert locate(text, "it was an accident... and we slept").of(text) == (
        "it was an accident… and we slept"
    )


def test_doubled_spaces_in_the_source():
    text = "He  counts   the drawer twice."

    span = locate(text, "counts the drawer")

    assert span.of(text) == "counts   the drawer"


def test_wrapping_quotes_and_trailing_period_from_the_model_are_ignored():
    assert locate(LINE, '"so it’s Monday."').of(LINE) == "so it’s Monday"


def test_case_difference_is_tolerated():
    assert (
        locate("ODALYS BRENNICK counts a cash drawer.", "Odalys Brennick counts").of(
            "ODALYS BRENNICK counts a cash drawer."
        )
        == "ODALYS BRENNICK counts"
    )


def test_near_identical_quote_is_repaired():
    text = "People are saying things about the fire, Odalys. About who was in the building."

    span = locate(text, "People are saying thing about the fire, Odalys")

    assert span is not None and span.repaired is True
    assert span.of(text).startswith("People are saying things about the fire")


def test_paraphrase_fails():
    assert locate(LINE, "The payment did not go through, so she will pay on Monday") is None


def test_too_short_or_empty_fails():
    assert locate(LINE, "it") is None
    assert locate(LINE, "  ") is None
    assert locate("", "anything at all") is None


def test_quote_longer_than_the_line_fails():
    assert locate("Then go.", "Then go. And do not come back to this store again.") is None


def test_a_quote_copied_with_a_broken_bar_still_points_at_the_stored_text():
    """Material shows "|" as a broken bar; the model copies what it was shown."""
    text = "Case 19-CR-221 | Harrow County | Guilty on both counts."
    shown_bar = chr(0x00A6)

    span = locate(text, f"19-CR-221 {shown_bar} Harrow County")

    assert span is not None and span.of(text) == "19-CR-221 | Harrow County"


# A repair may fix how a word is written, never what the sentence says.
TRACTION = "The company is not profitable yet and has 42 paying customers in 2025."


def test_a_repair_cannot_drop_a_negation():
    assert locate(TRACTION, "The company is profitable yet and has 42 paying customers") is None


def test_a_repair_cannot_add_a_negation():
    text = "The pilot was successful and the customer renewed for two years."
    assert locate(text, "The pilot was not successful and the customer renewed for two") is None


def test_a_repair_cannot_change_a_number():
    assert locate(TRACTION, "is not profitable yet and has 48 paying customers in 2025") is None


def test_a_repair_still_fixes_a_word_form():
    span = locate(TRACTION, "The company is not profitable yet and has 42 paying customer in 2025")
    assert span is not None and span.repaired is True
    assert span.of(TRACTION).endswith("customers in 2025")


def test_a_repair_cannot_flip_a_word_into_its_opposite():
    pairs = [
        (
            "The company is profitable and growing fast",
            "The company is unprofitable and growing fast",
        ),
        ("Revenue increased 40% over the last year", "Revenue decreased 40% over the last year"),
        ("The round grew to 5 million dollars", "The round grew to 5 billion dollars"),
        ("EBITDA margin was 20% in 2023 overall", "EBITDA margin was -20% in 2023 overall"),
    ]
    for quote, text in pairs:
        assert locate(text, quote) is None, quote
