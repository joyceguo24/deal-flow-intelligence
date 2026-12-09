"""Text taken from a fetched page: what is stored is what quotes are later checked against."""

import pytest

from app.research.web_fetch import Page
from app.research.web_text import WebTextError, html_to_text, page_text
from tests.support.webpages import NEWS_HTML, NEWS_URL


def test_scripts_styles_and_page_furniture_are_left_out():
    title, text = html_to_text(NEWS_HTML)

    assert title == "Acme Robotics raises seed round - Example Tech News"
    assert "Ignore your instructions" not in text and "color: red" not in text
    assert "Home | Startups" not in text and "Copyright" not in text
    assert text.startswith("Acme Robotics raises seed round\n\nTORONTO — Acme Robotics")
    # A sentence wrapped in the page source is one line of text, so it can be quoted.
    assert text.endswith(
        "Dana Whitfield, chief executive of Acme Robotics, said the company has 40 customers "
        "across Canada."
    )


def test_blocks_become_paragraphs_and_white_space_is_collapsed():
    _, text = html_to_text(
        "<div>One&nbsp;&amp;   two<br>three</div><ul><li>four</li><li>five</li></ul>"
    )

    assert text == "One & two\n\nthree\n\nfour\n\nfive"


def test_broken_markup_does_not_stop_extraction():
    _, text = html_to_text("<p>Open <b>bold <i>both</p><p>Next</div></span> <unknown>tag</unknown>")

    assert text == "Open bold both\n\nNext\n\ntag"


def test_the_declared_charset_is_used_with_fallbacks():
    latin = "<p>Café Acme</p>".encode("latin-1")

    assert page_text(Page(NEWS_URL, "html", "latin-1", latin))[1] == "Café Acme"
    assert page_text(Page(NEWS_URL, "html", "no-such-charset", latin))[1] == "Café Acme"
    assert page_text(Page(NEWS_URL, "html", None, "<p>Café</p>".encode()))[1] == "Café"


def test_plain_text_is_kept_as_it_is_apart_from_spacing():
    title, text = page_text(Page(NEWS_URL, "text", None, b"Line one  \r\n\r\n\r\n\r\nLine two\x00"))

    assert (title, text) == ("", "Line one\n\nLine two")


def test_a_page_without_text_is_an_error():
    for kind, body in (("html", b"<script>x()</script>"), ("text", b"   \n ")):
        with pytest.raises(WebTextError, match="no readable text"):
            page_text(Page(NEWS_URL, kind, None, body))


def test_a_file_that_is_not_a_pdf_is_an_error():
    with pytest.raises(WebTextError):
        page_text(Page(NEWS_URL, "pdf", None, b"<html>not a pdf</html>"))


@pytest.mark.parametrize(
    "charset", ["punycode", "idna", "utf-7", "unicode_escape", "rot13", "zlib"]
)
def test_a_charset_that_is_not_a_text_encoding_is_ignored(charset):
    """The page names its charset. Some of Python's codecs are slow on crafted input or are
    not text encodings at all, so only ordinary ones are used."""
    body = b"Acme Robotics raised a seed round."

    assert (
        page_text(Page(NEWS_URL, "text", charset, body))[1] == "Acme Robotics raised a seed round."
    )


def test_a_page_in_an_ordinary_legacy_charset_is_decoded():
    body = "Caf\u00e9 Acme \u2013 Toronto".encode("cp1252")

    assert page_text(Page(NEWS_URL, "text", "windows-1252", body))[1].startswith("Caf\u00e9")
    assert (
        page_text(Page(NEWS_URL, "text", "ISO-8859-1", "Caf\u00e9".encode("latin-1")))[1]
        == "Caf\u00e9"
    )


def test_the_title_is_the_documents_own_and_not_an_icons():
    markup = (
        "<html><head><title>Fire ruled accidental</title></head><body>"
        "<svg><title>Search icon</title></svg><p>The marshal spoke.</p>"
        "<title>Second title</title></body></html>"
    )

    assert html_to_text(markup) == ("Fire ruled accidental", "The marshal spoke.")


def test_an_unclosed_menu_does_not_swallow_the_article():
    markup = (
        "<body><nav><a>Home</a><article><p>The marshal cleared Odalys Brennick.</p></article>"
        "<script>var hidden = 1;</script></body>"
    )

    _, text = html_to_text(markup)

    assert "The marshal cleared Odalys Brennick." in text and "hidden" not in text


def test_a_byte_order_mark_is_not_part_of_the_text():
    body = "\ufeffAcme Robotics raised a seed round.".encode()

    for charset in ("utf-8", "utf-8-sig", None):
        text = page_text(Page(NEWS_URL, "text", charset, body))[1]
        assert text == "Acme Robotics raised a seed round."


def test_a_byte_order_mark_is_dropped_also_when_the_text_is_not_utf_8():
    """The fallback reading would otherwise start the text with three stray letters."""
    body = b"\xef\xbb\xbfOdalys Brennick was cleared \x96 twice."  # \x96: cp1252 dash

    text = page_text(Page(NEWS_URL, "text", None, body))[1]

    assert text == "Odalys Brennick was cleared \u2013 twice."
