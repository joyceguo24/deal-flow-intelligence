"""Build small PDF and PPTX decks for tests. Every company and person here is invented."""

import io
from collections.abc import Sequence


def pdf_deck(pages: Sequence[str], *, hidden: str | None = None, tiny: str | None = None) -> bytes:
    """A PDF with one page per string. `hidden` is drawn in white on page 1; `tiny` in
    1-point type."""
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=landscape(letter))
    for number, page in enumerate(pages, start=1):
        pdf.setFillColorRGB(0, 0, 0)
        pdf.setFont("Helvetica", 14)
        y = 540
        for line in page.split("\n"):
            pdf.drawString(50, y, line)
            y -= 22
        if number == 1 and hidden:
            pdf.setFillColorRGB(1, 1, 1)
            pdf.drawString(50, 60, hidden)
        if number == 1 and tiny:
            pdf.setFillColorRGB(0, 0, 0)
            pdf.setFont("Helvetica", 1)
            pdf.drawString(50, 40, tiny)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def pptx_deck(slides: Sequence[str], *, hidden: str | None = None) -> bytes:
    """A PPTX with one text box per slide. `hidden` is a white run on slide 1."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    deck = Presentation()
    layout = deck.slide_layouts[6]  # blank
    for number, text in enumerate(slides, start=1):
        slide = deck.slides.add_slide(layout)
        box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8), Inches(5))
        frame = box.text_frame
        frame.text = text
        if number == 1 and hidden:
            paragraph = frame.add_paragraph()
            run = paragraph.add_run()
            run.text = hidden
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            run.font.size = Pt(12)
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


ACME_PAGES = (
    "Acme Robotics\nWarehouse picking robots for mid-size retailers",
    "Traction\nWe reached $2.0M ARR in March 2026, up from $0.5M a year earlier.\n"
    "42 paying customers",
    "Team\nDana Whitfield, CEO: previously VP Operations at Corvin Logistics\n"
    "Ravi Okafor, CTO: robotics PhD, Halden Institute",
    "The round\nRaising a $4M seed round. Based in Toronto, Canada.",
)
