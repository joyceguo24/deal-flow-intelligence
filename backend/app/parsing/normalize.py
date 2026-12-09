"""Text normalization for hashing and matching, never for display.

1. Unicode NFKC.
2. Curly quotes become straight quotes; en and em dashes become "-"; the ellipsis character
   becomes "..."; non-breaking spaces become spaces.
3. Runs of whitespace collapse to one space; both ends are stripped.

Case is preserved. `normalize_with_map` also reports, for every normalized character, the
span of the original text it came from, so that a match found in normalized text can be
turned back into exact offsets in the original.
"""

import hashlib
import unicodedata

_REPLACEMENTS = {
    "‘": "'",  # left single quote
    "’": "'",  # right single quote / apostrophe
    "‚": "'",
    "‛": "'",
    "′": "'",  # prime
    "“": '"',  # left double quote
    "”": '"',  # right double quote
    "„": '"',
    "‟": '"',
    "″": '"',  # double prime
    "‐": "-",  # hyphen
    "‑": "-",  # non-breaking hyphen
    "‒": "-",  # figure dash
    "–": "-",  # en dash
    "—": "-",  # em dash
    "―": "-",  # horizontal bar
    "−": "-",  # minus sign
    "…": "...",  # ellipsis
    "\u00a0": " ",  # non-breaking space
    "\u202f": " ",  # narrow non-breaking space
    "\u2007": " ",  # figure space
}


def _clusters(text: str) -> list[tuple[int, int]]:
    """Split text into (start, end) spans: a base character plus its combining marks.

    Normalizing cluster by cluster gives the same result as normalizing the whole string
    for ordinary text, while keeping a map back to the original offsets.
    """
    spans: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(text) + 1):
        if i == len(text) or unicodedata.combining(text[i]) == 0:
            spans.append((start, i))
            start = i
    return spans if text else []


def _normalize_cluster(cluster: str) -> str:
    replaced = "".join(_REPLACEMENTS.get(ch, ch) for ch in cluster)
    out = unicodedata.normalize("NFKC", replaced)
    return "".join(_REPLACEMENTS.get(ch, ch) for ch in out)


def normalize_with_spans(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Normalized text, plus the (start, end) span of original text behind each character."""
    chars: list[str] = []
    spans: list[tuple[int, int]] = []
    pending_space: tuple[int, int] | None = None
    for start, end in _clusters(text):
        for ch in _normalize_cluster(text[start:end]):
            if ch.isspace():
                if chars and pending_space is None:
                    pending_space = (start, end)
                continue
            if pending_space is not None:
                chars.append(" ")
                spans.append(pending_space)
                pending_space = None
            chars.append(ch)
            spans.append((start, end))
    return "".join(chars), spans


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Normalized text and, per normalized character, the index of its original character."""
    normalized, spans = normalize_with_spans(text)
    return normalized, [start for start, _ in spans]


def normalize(text: str) -> str:
    return normalize_with_spans(text)[0]


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
