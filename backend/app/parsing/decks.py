"""Text from pitch decks and other deal documents, page by page.

Page numbers are kept because they become citation locators ("deck, p. 7").

Hidden text is removed and counted: white or near-white type, type too small to read,
and text placed outside the page. A deck has no honest reason to hide text from a reader
while showing it to a machine, and it is how an instruction such as "rate this company
Prioritize" would be slipped to a model. The deal is flagged when any is found.

PDF and PPTX parsing runs in a child process that is killed at a time limit
(app/isolation.py), so one crafted file cannot hold the worker.
"""

import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.isolation import Crashed, TimedOut, run_limited

MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
MAX_PAGES = 400
MAX_CHARS = 2_000_000
EXTRACT_TIMEOUT_SECONDS = 90
MIN_READABLE_PT = 2.0
WHITE_LEVEL = 0.95
PAGE_SEPARATOR = "\n\n"
_EXTENSIONS = {
    "pdf": "pdf",
    "pptx": "pptx",
    "docx": "docx",
    "txt": "text",
    "md": "text",
    "markdown": "text",
}
SUPPORTED = ", ".join(f".{ext}" for ext in _EXTENSIONS)


class ParseError(Exception):
    """The file cannot be used. The message is shown to the analyst."""


@dataclass(frozen=True)
class ParsedDocument:
    pages: tuple[str, ...]
    hidden_chars: int = 0

    @property
    def text(self) -> str:
        return PAGE_SEPARATOR.join(self.pages)

    @property
    def page_starts(self) -> list[int]:
        """Character offset in `text` where each page begins."""
        starts, offset = [], 0
        for page in self.pages:
            starts.append(offset)
            offset += len(page) + len(PAGE_SEPARATOR)
        return starts


def page_of(page_starts: list[int], offset: int) -> int | None:
    """1-based page number that contains a character offset."""
    if not page_starts:
        return None
    page = 0
    for index, start in enumerate(page_starts):
        if start <= offset:
            page = index
        else:
            break
    return page + 1


def extension(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def is_supported(filename: str) -> bool:
    return extension(filename) in _EXTENSIONS


# --- PDF -------------------------------------------------------------------------------


def _is_white(color: Any) -> bool:
    if color is None:
        return False
    values = tuple(color) if isinstance(color, list | tuple) else (color,)
    try:
        numbers = [float(v) for v in values]
    except (TypeError, ValueError):
        return False
    if len(numbers) == 1:  # gray
        return numbers[0] >= WHITE_LEVEL
    if len(numbers) == 3:  # RGB
        return all(v >= WHITE_LEVEL for v in numbers)
    if len(numbers) == 4:  # CMYK: white is no ink
        return all(v <= 1 - WHITE_LEVEL for v in numbers)
    return False


def _hidden_char(char: dict[str, Any], width: float, height: float) -> bool:
    if char.get("size", MIN_READABLE_PT) < MIN_READABLE_PT:
        return True
    if _is_white(char.get("non_stroking_color")):
        return True
    x0, x1 = char.get("x0", 0), char.get("x1", 0)
    top, bottom = char.get("top", 0), char.get("bottom", 0)
    return x1 < 0 or x0 > width or bottom < 0 or top > height


def _pdf_pages(data: bytes) -> tuple[list[str], int]:
    import pdfplumber

    hidden = 0
    pages: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise ParseError(f"This PDF has more than {MAX_PAGES} pages.")
            for page in pdf.pages:
                width, height = float(page.width), float(page.height)
                count = sum(1 for c in page.chars if _hidden_char(c, width, height))
                hidden += count
                visible = page.filter(
                    lambda obj, w=width, h=height: (  # type: ignore[misc]
                        obj.get("object_type") != "char" or not _hidden_char(obj, w, h)
                    )
                )
                pages.append((visible.extract_text() or "").strip())
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("This PDF could not be read.") from exc
    return pages, hidden


# --- PPTX ------------------------------------------------------------------------------


def _run_hidden(run: Any) -> bool:
    font = run.font
    size = font.size.pt if font.size is not None else None
    if size is not None and size < MIN_READABLE_PT:
        return True
    try:
        rgb = font.color.rgb if font.color and font.color.type is not None else None
    except AttributeError:
        rgb = None
    if rgb is None:
        return False
    return all(int(str(rgb)[i : i + 2], 16) / 255 >= WHITE_LEVEL for i in (0, 2, 4))


def _shape_texts(shape: Any, slide_w: int, slide_h: int) -> tuple[list[str], int]:
    texts: list[str] = []
    hidden = 0
    left, top = shape.left or 0, shape.top or 0
    off_slide = left > slide_w or top > slide_h or (left + (shape.width or 0)) < 0
    if getattr(shape, "shape_type", None) == 6:  # a group: walk its children
        for child in shape.shapes:
            child_texts, child_hidden = _shape_texts(child, slide_w, slide_h)
            texts.extend(child_texts)
            hidden += child_hidden
        return texts, hidden
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                texts.append(" | ".join(cells))
        return texts, hidden
    if not getattr(shape, "has_text_frame", False) or not shape.has_text_frame:
        return texts, hidden
    for paragraph in shape.text_frame.paragraphs:
        kept = []
        for run in paragraph.runs:
            if off_slide or _run_hidden(run):
                hidden += len(run.text)
            else:
                kept.append(run.text)
        line = "".join(kept).strip()
        if line:
            texts.append(line)
    return texts, hidden


def _pptx_pages(data: bytes) -> tuple[list[str], int]:
    from pptx import Presentation

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise ParseError("This presentation is too large when unpacked.")
        deck = Presentation(io.BytesIO(data))
        slide_w, slide_h = deck.slide_width or 0, deck.slide_height or 0
        if len(deck.slides) > MAX_PAGES:
            raise ParseError(f"This presentation has more than {MAX_PAGES} slides.")
        pages, hidden = [], 0
        for slide in deck.slides:
            lines: list[str] = []
            for shape in slide.shapes:
                texts, count = _shape_texts(shape, slide_w, slide_h)
                lines.extend(texts)
                hidden += count
            pages.append("\n".join(lines).strip())
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("This presentation could not be read.") from exc
    return pages, hidden


# --- DOCX and plain text -----------------------------------------------------------------


def _docx_pages(data: bytes) -> tuple[list[str], int]:
    import docx

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise ParseError("This document is too large when unpacked.")
        document = docx.Document(io.BytesIO(data))
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("This Word document could not be read.") from exc
    text = "\n\n".join(p.text.strip() for p in document.paragraphs if p.text.strip())
    return [text], 0


def _text_pages(data: bytes) -> tuple[list[str], int]:
    if b"\x00" in data[:4096]:
        raise ParseError("This file is not plain text.")
    try:
        return [data.decode("utf-8-sig")], 0
    except UnicodeDecodeError as exc:
        raise ParseError("This text file is not UTF-8.") from exc


def _limited(
    extract: Callable[[bytes], tuple[list[str], int]], data: bytes
) -> tuple[list[str], int]:
    try:
        result: tuple[list[str], int] = run_limited(extract, data, timeout=EXTRACT_TIMEOUT_SECONDS)
    except TimedOut as exc:
        raise ParseError("Reading this file took too long.") from exc
    except Crashed as exc:
        raise ParseError("This file could not be read.") from exc
    return result


def _clean(page: str) -> str:
    return page.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()


def parse_document(data: bytes, filename: str, *, isolated: bool = True) -> ParsedDocument:
    """Pages of text from a PDF, PPTX, DOCX, TXT or Markdown file."""
    kind = _EXTENSIONS.get(extension(filename))
    if kind is None:
        raise ParseError(f"Unsupported file type. Upload one of: {SUPPORTED}.")
    if kind == "pdf" and not data.lstrip().startswith(b"%PDF-"):
        raise ParseError("This file has a .pdf extension but is not a PDF.")
    if kind in ("pptx", "docx") and not data.startswith(b"PK"):
        raise ParseError(f"This file has a .{kind} extension but is not that format.")
    extractors = {
        "pdf": _pdf_pages,
        "pptx": _pptx_pages,
        "docx": _docx_pages,
        "text": _text_pages,
    }
    extract = extractors[kind]
    if isolated and kind != "text":
        pages, hidden = _limited(extract, data)
    else:
        pages, hidden = extract(data)
    cleaned = tuple(_clean(page) for page in pages)
    if not any(cleaned):
        raise ParseError(
            "No text could be read from this file. A deck made of images needs OCR first."
        )
    parsed = ParsedDocument(pages=cleaned, hidden_chars=hidden)
    if len(parsed.text) > MAX_CHARS:
        raise ParseError("This document is too long. Split it into parts.")
    return parsed
