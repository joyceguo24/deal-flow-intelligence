"""The quote locator.

Models copy text almost exactly: they straighten quotes, change dashes, or drop a trailing
period. The locator tolerates that and nothing more. Character offsets are always computed
here, never taken from the model.

A fuzzy repair may fix how a word is written ("customer" for "customers"), never what the
sentence says. The quote and the text must have the same words in the same order; two
words may differ only by an inflection suffix (-s, -es, -ed, -ing), so "unprofitable",
"decreased" or "billion" never stand in for "profitable", "increased" or "million". Every
number, with its sign, currency and unit, must be identical. A high similarity score alone
would accept "is profitable" against "is not profitable".
"""

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from app.parsing.normalize import normalize, normalize_with_map
from app.research.material import fold_bars

MIN_QUOTE_CHARS = 4
FUZZY_MIN_SCORE = 92
FUZZY_MIN_COVERAGE = 0.8
_WRAPPERS = " \"'."
_WORD = re.compile(r"[\w']+")
_INFLECTIONS = frozenset({"s", "es", "ed", "d", "ing", "'s"})
_NUMBER_WITH_MARKS = re.compile(
    r"[-+\u2212<>~$\u20ac\u00a3]*\d[\d,.]*\s?(?:%|percent\b|thousand\b|million\b|billion\b|[kmb]n?\b)?"
)


@dataclass(frozen=True)
class Span:
    start: int  # offsets into the original text
    end: int
    repaired: bool  # true if the locator had to fix the quote

    def of(self, text: str) -> str:
        """The stored quote: always the original text between the offsets."""
        return text[self.start : self.end]


def _word_form(a: str, b: str) -> bool:
    """The same word, or one is the other plus an inflection suffix."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return not any(c.isdigit() for c in a + b) and (
        long.startswith(short) and long[len(short) :] in _INFLECTIONS
    )


def _same_words(quote: str, stretch: str) -> bool:
    wanted, found = quote.casefold(), stretch.casefold()
    wanted_words, found_words = _WORD.findall(wanted), _WORD.findall(found)
    return (
        len(wanted_words) == len(found_words)
        and all(_word_form(a, b) for a, b in zip(wanted_words, found_words, strict=True))
        and _NUMBER_WITH_MARKS.findall(wanted) == _NUMBER_WITH_MARKS.findall(found)
    )


def _to_word_edges(text: str, start: int, end: int) -> tuple[int, int]:
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "'"):
        start -= 1
    while end < len(text) and (text[end].isalnum() or text[end] == "'"):
        end += 1
    return start, end


def _fuzzy(quote: str, norm_text: str) -> tuple[int, int] | None:
    """Accept only a near-identical stretch of the text that says the same thing."""
    if len(quote) > len(norm_text):
        return None
    match = fuzz.partial_ratio_alignment(quote, norm_text)
    if match is None or match.score < FUZZY_MIN_SCORE:
        return None
    start, end = _to_word_edges(norm_text, match.dest_start, match.dest_end)
    if end - start < FUZZY_MIN_COVERAGE * len(quote):
        return None
    if not _same_words(quote, norm_text[start:end]):
        return None
    return start, end


def locate(text: str, quote: str, *, exact_only: bool = False) -> Span | None:
    # Bars are compared as bars, whatever their look: material shows them broken (see
    # research/material.py). The fold is one character for one, so the span is exact.
    norm_text, index = normalize_with_map(fold_bars(text))
    wanted = normalize(fold_bars(quote)).strip(_WRAPPERS)
    if len(wanted) < MIN_QUOTE_CHARS or not norm_text:
        return None
    position = norm_text.find(wanted)
    if position < 0:
        position = norm_text.casefold().find(wanted.casefold())
    if position >= 0:
        return Span(index[position], index[position + len(wanted) - 1] + 1, repaired=False)
    if exact_only:
        return None
    found = _fuzzy(wanted, norm_text)
    if found is None:
        return None
    start, end = found
    return Span(index[start], index[end - 1] + 1, repaired=True)
