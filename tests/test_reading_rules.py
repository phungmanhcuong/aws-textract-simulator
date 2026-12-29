"""Pages that were read wrongly before, each reduced to the few lines that matter.

Written as stories (mockkit): Given / When / Then."""
import io

import pytest
from mockkit.story import feature

pytest.importorskip("pdfplumber")
canvas = pytest.importorskip("reportlab.pdfgen.canvas")

from textract_simulator import analyze_document  # noqa: E402
from textract_simulator.evaluation import form_pairs, text_of  # noqa: E402

pytestmark = feature("Reading a PDF")


def pdf(draw) -> bytes:
    """draw(put, c): put(x, y from the top, text, size=10, bold=False)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792), invariant=1)

    def put(x, y, text, size=10, bold=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(x, 792 - y, text)
    draw(put, c)
    c.save()
    return buf.getvalue()


def blocks(data, features=("LAYOUT", "TABLES")):
    out = analyze_document(data, list(features), response="sync")["Blocks"]
    by_id = {b["Id"]: b for b in out}
    return out, lambda kind: [text_of(b, by_id) for b in out if b["BlockType"] == kind]


LEFT = ["Crews will test the isolation valves across", "buildings A to D on Saturday morning before", "the offices open. Water will be off for a",
        "short time and the pressure returns slowly", "to every floor. Please tell your visitors in", "advance so that nobody is surprised by it.",
        "The work was planned with the city and will", "not be repeated this year or the next one."]


def staggered(put, c):
    put(54, 60, "Maintenance notice", 16, True)
    for i, text in enumerate(LEFT):
        put(54, 110 + 14 * i, text)
    put(330, 112, "Steps to prepare your office", 12, True)
    y = 134
    for item in (("Shut the supply valves of coffee machines", "and ice makers."), ("Store drinking water for the people who", "work on site."),
                 ("Tell the cleaning crew that the east door", "is closed.")):
        put(332, y, "\u2022")
        put(344, y, item[0])
        put(344, y + 12.5, item[1])
        y += 29


def test_two_columns_whose_lines_are_not_level(story):
    """Columns are found when their lines stand at different heights, and a list in one of them is read whole."""
    story.given("a notice in two columns with different line heights and a bulleted list on the right")
    with story.when("it is analysed"):
        out, texts = blocks(pdf(staggered))
    with story.then("the left column is one paragraph"):
        assert " ".join(LEFT) in texts("LAYOUT_TEXT")
    with story.then("the list has its three items, each with its second line"):
        by_id = {b["Id"]: b for b in out}
        lists = [b for b in out if b["BlockType"] == "LAYOUT_LIST"]
        items = [text_of(by_id[i], by_id) for b in lists for r in b["Relationships"] for i in r["Ids"]]
        assert items == ["Shut the supply valves of coffee machines and ice makers.", "Store drinking water for the people who work on site.",
                         "Tell the cleaning crew that the east door is closed."]
    with story.then("nothing on the page is taken for a table"):
        assert texts("TABLE") == [] and "Steps to prepare your office" in texts("LAYOUT_SECTION_HEADER")


def test_a_label_and_a_value_without_a_space_between(story):
    """A PDF may leave out the space between a bold label and its value; they are still two words."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    story.given("'Full Name:' in bold and 'Catherine' 2.6 points after it, without a space character")

    def draw(put, c):
        put(60, 100, "Full Name:", 9.5, True)
        put(60 + stringWidth("Full Name:", "Helvetica-Bold", 9.5) + 2.6, 100, "Catherine Morales", 9.5)
    with story.when("it is analysed for forms"):
        out, texts = blocks(pdf(draw), ("FORMS",))
    with story.then("the words are apart"):
        assert [b["Text"] for b in out if b["BlockType"] == "WORD"] == ["Full", "Name:", "Catherine", "Morales"]
    with story.then("the form field has its value"):
        assert form_pairs(out) == [("Full Name:", "Catherine Morales")]


def test_letter_spaced_headings_stay_whole(story):
    """A heading set with wide, even spaces between its letters is not cut into letters."""
    story.given("a word set with 3 points between its letters")

    def draw(put, c):
        t = c.beginText(60, 700)
        t.setFont("Helvetica-Bold", 12)
        t.setCharSpace(2.6)
        t.textOut("OVERVIEW")
        c.drawText(t)
    with story.when("it is analysed"):
        out, _ = blocks(pdf(draw), ("LAYOUT",))
    with story.then("it is one word"):
        assert [b["Text"] for b in out if b["BlockType"] == "WORD"] == ["OVERVIEW"]


def test_checkbox_labels_under_each_other(story):
    """A checkbox keeps its own label, also when the label wraps and another checkbox follows below."""
    story.given("a consent that wraps under its box, and two options close below each other")

    def draw(put, c):
        for y in (100, 140, 154):
            c.rect(60, 792 - y, 8, 8)
        put(72, 100, "I confirm that all the details that are listed above are accurate and")
        put(60, 112, "complete to the best of my knowledge.")
        put(72, 140, "Adult literacy tutoring in the evening")
        put(72, 154, "Event setup and registration of guests")
    with story.when("the page is analysed for forms"):
        out, _ = blocks(pdf(draw), ("FORMS",))
    with story.then("there are three fields with their whole labels"):
        assert form_pairs(out) == [
            ("I confirm that all the details that are listed above are accurate and complete to the best of my knowledge.", "[ ]"),
            ("Adult literacy tutoring in the evening", "[ ]"), ("Event setup and registration of guests", "[ ]")]


def test_a_reference_at_the_start_of_a_line_is_no_list_item(story):
    """'6.2 of the agreement' at the start of a line goes on with the sentence."""
    story.given("a sentence whose second line starts with '6.2 of'")

    def draw(put, c):
        put(60, 60, "Service report", 16, True)
        put(60, 100, "All credits are granted within thirty days, as it is set out in full in the section")
        put(60, 113, "6.2 of the agreement between the two parties.")
    with story.when("the page is analysed"):
        out, texts = blocks(pdf(draw))
    with story.then("it is one paragraph and no list"):
        assert texts("LAYOUT_LIST") == [] and len(texts("LAYOUT_TEXT")) == 1


def test_a_checklist_with_rules_is_no_text_in_columns(story):
    """A table with rules across it stays a table, although its cells hold running text."""
    story.given("a table of twelve rows with a rule under each row")

    def draw(put, c):
        put(60, 60, "Vehicle inspection", 16, True)
        put(60, 100, "Component", 10, True)
        put(320, 100, "Notes", 10, True)
        for i in range(12):
            put(60, 122 + 22 * i, f"Front and rear lamps number {i + 1}")
            put(320, 122 + 22 * i, "All of them light up when tested today.")
            c.line(56, 792 - 128 - 22 * i, 540, 792 - 128 - 22 * i)
    with story.when("it is analysed"):
        out, _ = blocks(pdf(draw))
    with story.then("it has 13 rows and 2 columns"):
        cells = [b for b in out if b["BlockType"] == "CELL"]
        assert (max(c["RowIndex"] for c in cells), max(c["ColumnIndex"] for c in cells)) == (13, 2)
