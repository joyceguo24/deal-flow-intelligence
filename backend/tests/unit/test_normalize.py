import unicodedata

import pytest

from app.parsing.normalize import normalize, normalize_with_map, normalize_with_spans


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("“We got him,” she said.", '"We got him," she said.'),
        ("It’s over", "It's over"),
        ("wait — no", "wait - no"),
        ("1999–2004", "1999-2004"),
        ("and then…", "and then..."),
        ("non breaking", "non breaking"),
        ("  doubled   spaces\tand\nnewlines  ", "doubled spaces and newlines"),
        ("ﬁne print", "fine print"),  # NFKC expands the ligature
        ("Case Is Preserved", "Case Is Preserved"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_normalize_is_idempotent():
    text = "  “A” — b…  c  "
    assert normalize(normalize(text)) == normalize(text)


def test_combining_marks_match_whole_string_nfkc():
    decomposed = "José said café"
    assert normalize(decomposed) == unicodedata.normalize("NFKC", decomposed)


@pytest.mark.parametrize(
    "text",
    [
        "plain text",
        "  leading and   internal   spaces ",
        "curly “quotes” and an ellipsis… then more",
        "em—dash and ﬁ ligature",
        "José said “no”",
    ],
)
def test_map_points_each_normalized_character_at_its_source(text):
    normalized, index = normalize_with_map(text)
    assert normalized == normalize(text)
    assert len(index) == len(normalized)
    assert index == sorted(index)
    _, spans = normalize_with_spans(text)
    assert index == [start for start, _ in spans]
    for position, ch in enumerate(normalized):
        start, end = spans[position]
        source = text[start:end]
        # The source cluster normalizes to something containing this character.
        assert ch in normalize(source) or (ch == " " and source.isspace())


def test_spans_recover_the_original_substring():
    text = "He said  “nobody’s ever gonna find out” … quietly."
    normalized, spans = normalize_with_spans(text)
    needle = "nobody's ever gonna find out"
    pos = normalized.find(needle)
    assert pos >= 0
    start, end = spans[pos][0], spans[pos + len(needle) - 1][1]
    assert text[start:end] == "nobody’s ever gonna find out"


def test_ellipsis_maps_all_three_dots_to_one_source_character():
    normalized, spans = normalize_with_spans("a…b")
    assert normalized == "a...b"
    assert spans[1] == spans[2] == spans[3] == (1, 2)
