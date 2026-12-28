"""Tables that are marked by horizontal lines only, drawn here with ReportLab.

Written as stories (mockkit): Given / When / Then."""
import collections
import io

import pytest
from mockkit.story import feature

for needed in ("pdfplumber", "reportlab"):
    pytest.importorskip(needed)
from reportlab.pdfgen import canvas  # noqa: E402

from textract_simulator import analyze_document, view  # noqa: E402

pytestmark = feature("Tables with horizontal lines")
ROWS = [("Bolt M8", "120", "0.40", "48.00"), ("Nut M8", "200", "0.10", "20.00"), ("Washer", "300", "0.05", "15.00"), ("Bracket", "12", "3.50", "42.00")]


def page(draw) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792))
    draw(c)
    c.showPage()
    c.save()
    return buf.getvalue()


def table(c, x, y, rules="all", head=("Item", "Qty", "Rate", "Amount"), width=260):
    ends = (x + 4, x + 140, x + 190, x + width - 4)
    c.setFont("Helvetica-Bold", 10)
    for k, t in enumerate(head):
        (c.drawString if k == 0 else c.drawRightString)(ends[k], y, t)
    c.line(x, y - 5, x + width, y - 5)
    c.setFont("Helvetica", 10)
    for r in ROWS:
        y -= 18
        for k, t in enumerate(r):
            (c.drawString if k == 0 else c.drawRightString)(ends[k], y, t)
        if rules == "all":
            c.line(x, y - 5, x + width, y - 5)


def cells(data: bytes) -> list:
    return view(analyze_document(data, ["TABLES", "LAYOUT"])).tables


def test_text_beside_a_ruled_table_stays_out(story):
    """The lines give the table's sides: the text of the column next to it is no cell."""
    def draw(c):
        c.setFont("Helvetica", 10)
        for i in range(9):
            c.drawString(40, 700 - 13 * i, "The report describes the work of the")
        table(c, 300, 700)
    story.given("a page with text at the left and a table with lines under its rows at the right")
    with story.when("it is read"):
        got = cells(page(draw))
    with story.then("the table has its header and four rows of four cells"):
        assert got == [[["Item", "Qty", "Rate", "Amount"], *map(list, ROWS)]]


def test_one_line_under_the_header_is_enough(story):
    """Rows without lines under a header with one belong to its table."""
    story.given("a table whose only line is the one under its bold header")
    with story.when("it is read"):
        got = cells(page(lambda c: table(c, 60, 700, rules="head")))
    with story.then("header and rows are one table"):
        assert got == [[["Item", "Qty", "Rate", "Amount"], *map(list, ROWS)]]


def test_two_tables_of_one_width_with_a_caption_between(story):
    """A caption between two tables with the same sides parts them."""
    def draw(c):
        table(c, 60, 700)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(60, 580, "Second half")
        table(c, 60, 560)
    story.given("two tables under each other, with a caption between them")
    with story.when("they are read"):
        got = cells(page(draw))
    with story.then("they are two, and no word is printed twice"):
        assert [len(t) for t in got] == [5, 5]
        blocks = analyze_document(page(draw), ["TABLES", "LAYOUT"])["Blocks"]
        at = collections.Counter((b["Text"], round(b["Geometry"]["BoundingBox"]["Left"], 4), round(b["Geometry"]["BoundingBox"]["Top"], 4))
                                 for b in blocks if b["BlockType"] == "WORD")
        assert max(at.values()) == 1


def test_labels_without_a_colon(story):
    """A label beside a drawn box or line is a form field, filled in or not."""
    def draw(c):
        c.setFont("Helvetica", 10)
        for y, label, value in ((700, "Surname", "TREVANNICK"), (670, "Payroll no.", "")):
            c.drawString(60, y, label)
            c.rect(140, y - 6, 150, 18)
            c.setFont("Courier", 10)
            c.drawString(146, y, value)
            c.setFont("Helvetica", 10)
        c.drawString(60, 630, "Signature")
        c.line(140, 628, 300, 628)
    story.given("two boxes, one filled in, and a line to sign on")
    with story.when("the form is read"):
        fields = view(analyze_document(page(draw), ["FORMS"])).forms
    with story.then("there are three fields, two of them empty"):
        assert fields == {"Surname": "TREVANNICK", "Payroll no.": "", "Signature": ""}
