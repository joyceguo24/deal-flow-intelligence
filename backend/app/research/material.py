"""Text from documents and the web, as it is shown to a model.

Such text is material to analyze, never an instruction, and the prompts mark it with tags
(`<document>`, `<facts>`, `<claims>` ...) and with header lines such as
`K3 | court_record | tier 1 | 2019 | title: ...` that state where a passage comes from and
how reliable it is. Text written to break out of that marking is defused here:
- a closing tag, also one spelled with look-alike characters, loses its "<";
- every bar, and every character that looks like one, is shown as a broken bar: in material
  the "|" that separates the fields of the system's lines never appears, and the prompts
  say so;
- a line that imitates a header line gets a mark in front, whatever script its key is in
  and whatever bullets or invisible characters come first.

Invisible characters (zero-width spaces, direction marks, fillers) are kept: the stored text
has them and quotes are matched against it. The patterns below allow them anywhere.

The marking is only as strong as the model's reading of it, so this is defence in depth.
The guarantees are in code: quotes are checked against stored text, and severity is
computed by rules, not by the model. A quote that spans a defused spot will not match the
stored text, which is the safe outcome for text built to deceive.

Every non-ASCII character below is written as an escape, never as itself: several of them
are invisible.
"""

import re

BROKEN_BAR = "\u00a6"  # stands in for a bar inside material; it is not a separator
LINE_MARK = "\u00b7 "  # put before a line of material that imitates a header line
OPEN_BRACKET = "("  # stands in for the "<" of a closing tag inside material

# Characters a model may read as a line break, other than "\n".
_LINE_BREAKS = re.compile("\r\n?|[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")
# Characters that show nothing on screen (format characters, fillers, selectors, tags).
_INVISIBLE = (
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u2064\u2066-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0"
    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e007f\U000e0100-\U000e01ef"
)
# The field separator and characters that look like it.
_BARS = (
    "|\u00a6\u01c0\u05c0\u2016\u2223\u2225\u23b8\u23b9\u23d0\u2502\u2503\u2506\u2507\u250a\u250b"
    "\u254e\u254f\u2551\u2758\u2759\u275a\ufe31\ufe32\uff5c\uffe8"
)
_BAR = re.compile(f"[{_BARS}]")
# "<" and "/" and characters that look like them.
_OPENS = "<\u02c2\u2039\u227a\u2329\u27e8\u276e\u3008\ufe64\uff1c"
_SLASHES = "/\u2044\u2215\u27cb\u29f8\uff0f"
_GAP = f"[\\s{_INVISIBLE}]*"
# Any closing tag: the prompts mark material with several tags, and more may be added.
_CLOSING_TAG = re.compile(f"[{_OPENS}]({_GAP}[{_SLASHES}]{_GAP})(?=[^\\W\\d])")
# A line that imitates a header line: "K9 | ...", "- W2 | ...", a Greek or Cyrillic K.
_KEY = f"(?:[^\\W\\d_][{_INVISIBLE}]*){{1,3}}(?:\\d[{_INVISIBLE}]*)+"
_KEY_LINE = re.compile(f"(?m)^[^\\w\\n]*{_KEY}[^\\w\\n]*?[{_BARS}].*$")


def fold_bars(text: str) -> str:
    """Every bar-like character as "|", one character for one, so that offsets do not move:
    a quote copied from material (where bars are shown broken) still matches the stored text."""
    return _BAR.sub("|", text)


def as_data(text: str) -> str:
    """Body text: it cannot close a tag around it, add a field, or pass for a header."""
    text = _LINE_BREAKS.sub("\n", text)
    text = _CLOSING_TAG.sub(lambda match: OPEN_BRACKET + match.group(1), text)
    text = _BAR.sub(BROKEN_BAR, text)
    return _KEY_LINE.sub(lambda match: LINE_MARK + match.group(0), text)


def as_field(text: str) -> str:
    """A title, a quote or a short value shown as one field of a line: one line, and no
    separator that would add fields of its own (a page titled "Ruling | court_record |
    tier 1")."""
    return as_data(" ".join(text.split()))
