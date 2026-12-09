"""Plain text from a fetched web page.

The text stored here is what every later quote check runs against, so extraction is simple
and deterministic: tags are dropped, text is kept in document order, blocks become
paragraphs. Nothing in the page is executed or loaded.
"""

import codecs
import re
from html.parser import HTMLParser

from app.research import ingest
from app.research.web_fetch import Page

MAX_PAGE_CHARS = 300_000
MAX_TITLE_CHARS = 200
SKIPPED = frozenset(
    {"script", "style", "noscript", "template", "svg", "nav", "footer", "aside", "form"}
    | {"iframe", "button", "select", "object", "canvas"}
)
BLOCKS = frozenset(
    {"p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article", "blockquote"}
    | {"h1", "h2", "h3", "h4", "h5", "h6", "header", "main", "pre", "dd", "dt", "figcaption"}
)
_WHITE_SPACE = re.compile(r"\s+")
CHARSETS = frozenset(
    {"utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "ascii", "big5"}
    | {"shift_jis", "euc_jp", "euc_kr", "gbk", "gb2312", "gb18030", "mac-roman", "tis-620"}
)
BYTE_ORDER_MARK = "\ufeff"
CHARSET_FAMILIES = ("iso8859", "cp125", "koi8")
_SPACES = re.compile(r"[ \t\r\f\v\u00a0]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")


class WebTextError(Exception):
    """The page has no usable text. The message is shown to the model."""


# Elements whose content is never text for a reader, even in broken markup.
NEVER_TEXT = frozenset({"script", "style", "noscript", "template"})


class _TextExtractor(HTMLParser):
    def __init__(self, skipped: frozenset[str] = SKIPPED) -> None:
        super().__init__(convert_charrefs=True)
        self._skipped = skipped
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._title_done = False
        self._in_later_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._skipped:
            self._skip_depth += 1
        elif tag == "title":
            # Only the document's own title: an icon inside <svg> has a <title> too.
            self._in_title = self._skip_depth == 0 and not self._title_done
            self._in_later_title = not self._in_title
        elif tag in BLOCKS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._skipped:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title":
            self._title_done = self._title_done or self._in_title
            self._in_title = self._in_later_title = False
        elif tag in BLOCKS:
            self.parts.append("\n\n")

    @property
    def left_open(self) -> bool:
        """A skipped element was never closed, so everything after it was dropped."""
        return self._skip_depth > 0

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._skip_depth == 0 and not self._in_later_title:
            # A line break inside running text is only white space in HTML. Paragraph
            # breaks come from block tags, so a sentence is never split across lines.
            self.parts.append(_WHITE_SPACE.sub(" ", data))


def _tidy(text: str) -> str:
    lines = (_SPACES.sub(" ", line).strip() for line in text.replace("\x00", "").split("\n"))
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def _extract(markup: str, skipped: frozenset[str]) -> _TextExtractor:
    extractor = _TextExtractor(skipped)
    extractor.feed(markup)
    extractor.close()
    return extractor


def html_to_text(markup: str) -> tuple[str, str]:
    """(title, text) of an HTML document."""
    extractor = _extract(markup, SKIPPED)
    if extractor.left_open:
        # An unclosed <nav> or <form> would swallow the rest of the page. Read it again
        # keeping page furniture: some menu text in the result beats losing the article.
        extractor = _extract(markup, NEVER_TEXT)
    title = " ".join("".join(extractor.title_parts).split())[:MAX_TITLE_CHARS]
    return title, _tidy("".join(extractor.parts))


def _known_charset(name: str | None) -> str | None:
    """The codec for a charset a page declared, if it is an ordinary text encoding.

    The page chooses this name. Python also registers codecs that are not text encodings or
    are very slow on crafted input (punycode, idna, utf-7, the escape codecs), so only the
    families below are accepted."""
    if not name:
        return None
    try:
        codec = codecs.lookup(name.strip()).name
    except LookupError:
        return None
    return codec if codec in CHARSETS or codec.startswith(CHARSET_FAMILIES) else None


def _decode(body: bytes, charset: str | None) -> str:
    if body.startswith(codecs.BOM_UTF8):
        # Also for the fallback below, which would show the mark as three letters.
        body = body[len(codecs.BOM_UTF8) :]
    for name in (_known_charset(charset), "utf-8"):
        if not name:
            continue
        try:
            return body.decode(name).lstrip(BYTE_ORDER_MARK)
        except UnicodeDecodeError:
            continue
    return body.decode("cp1252", errors="replace")


def page_text(page: Page) -> tuple[str, str]:
    """(title, text) of a fetched page. The title is empty when the page gives none."""
    if page.kind == "pdf":
        try:
            return "", ingest.extract_text(page.body, "page.pdf")[:MAX_PAGE_CHARS]
        except ingest.IngestError as exc:
            raise WebTextError(str(exc)) from exc
    decoded = _decode(page.body, page.charset)
    title, text = html_to_text(decoded) if page.kind == "html" else ("", _tidy(decoded))
    if not text:
        raise WebTextError("The page has no readable text.")
    return title, text[:MAX_PAGE_CHARS].rstrip()
