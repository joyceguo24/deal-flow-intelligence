"""Numbers in the free text the model writes around claims.

Claims are grounded one by one (grounding.py). Summaries, the fit rationale, fit reason
explanations, red flags and the company snapshot are prose with no citations of their own,
so a number there could come from nowhere. Each sentence that states a number none of the
memo's verified quotes contains is removed, and the removals are counted.
"""

import re

from app.validation.numbers import Quantity, quantities, stated_amounts, unsupported_numbers

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


class FreeTextCheck:
    def __init__(self, quotes: list[str], *, extra: list[str] | None = None) -> None:
        # `extra` is trusted text whose numbers may be repeated, such as the firm's thesis.
        self._support = [*quotes, *(extra or [])]
        self.removed = 0

    def text(self, value: str) -> str:
        kept = []
        for sentence in _SENTENCE_END.split(" ".join(value.split())):
            if sentence and unsupported_numbers(sentence, self._support):
                self.removed += 1
            elif sentence:
                kept.append(sentence)
        return " ".join(kept)

    def label(self, value: str | None) -> str | None:
        """A short snapshot field. Kept whole unless it states an amount no quote holds."""
        value = " ".join((value or "").split())
        if not value:
            return None
        if unsupported_numbers(stated_amounts(value), self._support):
            self.removed += 1
            return None
        return value

    def amount(self, value: int | None) -> int | None:
        if value is None:
            return None
        wanted = Quantity(value=float(value), percent=False)
        if any(wanted.same_as(have) for text in self._support for have in quantities(text)):
            return value
        self.removed += 1
        return None
