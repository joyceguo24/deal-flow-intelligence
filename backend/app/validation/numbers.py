"""Numbers in claims and quotes, compared after normalizing units.

"$2M ARR", "$2.0 million" and "2,000,000" are the same number; "40%" is a percentage and
never equal to 40 customers. A claim may only state numbers its supporting quotes contain.
"""

import re
from dataclasses import dataclass

RELATIVE_TOLERANCE = 0.005
_MULTIPLIERS = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "mm": 1e6,
    "mn": 1e6,
    "million": 1e6,
    "b": 1e9,
    "bn": 1e9,
    "billion": 1e9,
}
_NUMBER = re.compile(
    r"(?<![\w.])(?P<currency>[$€£])?\s?"
    r"(?P<value>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s?(?P<unit>%|percent\b|thousand\b|million\b|billion\b|mm\b|mn\b|bn\b|[kKmMbB]\b)?",
)


@dataclass(frozen=True)
class Quantity:
    value: float
    percent: bool

    def same_as(self, other: "Quantity") -> bool:
        if self.percent != other.percent:
            return False
        if self.value == other.value:
            return True
        largest = max(abs(self.value), abs(other.value))
        return abs(self.value - other.value) <= RELATIVE_TOLERANCE * largest


def quantities(text: str) -> list[Quantity]:
    """Every number in the text, with its magnitude applied."""
    found: list[Quantity] = []
    for match in _NUMBER.finditer(text):
        raw = match.group("value").replace(",", "")
        try:
            value = float(raw)
        except ValueError:  # pragma: no cover - the pattern only matches numbers
            continue
        unit = (match.group("unit") or "").lower()
        percent = unit in ("%", "percent")
        if unit and not percent:
            value *= _MULTIPLIERS[unit]
        found.append(Quantity(value=value, percent=percent))
    return found


def unsupported_numbers(claim_text: str, quotes: list[str]) -> list[Quantity]:
    """Numbers in the claim that none of the quotes contain."""
    available = [q for quote in quotes for q in quantities(quote)]
    return [
        wanted
        for wanted in quantities(claim_text)
        if not any(wanted.same_as(have) for have in available)
    ]


def stated_amounts(text: str) -> str:
    """Only the numbers written as amounts (with a currency, a unit or a percent sign).
    "3D", "24/7" and "COVID-19" are names, not figures."""
    return " ".join(
        m.group(0) for m in _NUMBER.finditer(text) if m.group("currency") or m.group("unit")
    )
