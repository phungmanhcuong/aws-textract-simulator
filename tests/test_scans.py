"""Pictures of pages: scans, photos and faxes, read with the free OCR engine of the [ocr] extra.

Written as stories (mockkit): Given / When / Then."""
import io
import json
import re
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

for needed in ("pdfplumber", "rapidocr", "onnxruntime", "cv2"):
    pytest.importorskip(needed)
REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "benchmarks/scans"), str(REPO)]
from PIL import Image  # noqa: E402
from qualities import picture, scan  # noqa: E402

from textract_simulator import UnsupportedFormatError, analyze_document, view  # noqa: E402
from tools.recorder.documents import document  # noqa: E402

pytestmark = feature("Reading scans and photos")

ROUNDS = REPO / "benchmarks/docx_vs_pdf_textract"
INVOICE = ROUNDS / "round12/pdf/tax_invoice.pdf"


def words(response) -> list:
    return [b["Text"] for b in response["Blocks"] if b["BlockType"] == "WORD"]


def printed(document_: Path) -> set:
    layer = json.loads((document_.parents[1] / "truth" / f"{document_.stem}.text.json").read_text())
    return {w[4] for w in layer["pages"][0]["words"] if re.fullmatch(r"[A-Za-z]{4,}", w[4])}


@pytest.mark.parametrize("quality, least", [("dpi_150", 0.98), ("dirty", 0.95), ("photo", 0.95), ("fax", 0.9)])
def test_a_scanned_invoice_is_read(story, quality, least):
    """The words and the table of a scanned invoice are read, whatever the scanner did to it."""
    story.given(f"an invoice scanned as {quality!r}: a PDF that holds only a picture")
    data = scan(INVOICE.read_bytes(), 0, quality)
    with story.when("it is analysed"):
        out = analyze_document(data, ["TABLES"], response="sync")
    with story.then(f"at least {least:.0%} of its words are read"):
        want = printed(INVOICE)
        assert len(want & set(words(out))) >= least * len(want)
    with story.then("its table has the six columns and the prices"):
        table = view(out).tables[0]
        assert len(table[0]) == 6
        assert any("$1,122.00" in row[-1] for row in table)


def test_a_page_on_its_side_keeps_its_places(story):
    """A page scanned sideways is read, and every box is given where it is on the scan."""
    story.given("a delivery note, upright and turned by 90 degrees")
    upright = Image.open(io.BytesIO(document("png")))
    turned = io.BytesIO()
    upright.rotate(90, expand=True).save(turned, "PNG")
    with story.when("both are read"):
        a = analyze_document(document("png"), [], response="sync")
        b = analyze_document(turned.getvalue(), [], response="sync")
    with story.then("the words are the same"):
        assert words(a) == words(b) and "48213" in words(b)
    with story.then("what was at the top is now at the left, standing on end"):
        box = {w["Text"]: w["Geometry"]["BoundingBox"] for w in b["Blocks"] if w["BlockType"] == "WORD"}["48213"]
        old = {w["Text"]: w["Geometry"]["BoundingBox"] for w in a["Blocks"] if w["BlockType"] == "WORD"}["48213"]
        assert abs(box["Left"] - old["Top"]) < 0.01 and abs(1 - box["Top"] - box["Height"] - old["Left"]) < 0.01


def test_a_scan_between_typed_pages(story):
    """A PDF may mix pages with text and scanned pages."""
    from pypdf import PdfReader, PdfWriter
    story.given("a PDF of a typed page and a scanned page")
    w = PdfWriter()
    for part in (document("one"), scan(document("one"), 0, "dpi_150")):
        w.append(PdfReader(io.BytesIO(part)))
    out = io.BytesIO()
    w.write(out)
    with story.when("it is analysed"):
        r = analyze_document(out.getvalue(), ["TABLES"])
    with story.then("both pages have their words and their table"):
        for page in (1, 2):
            blocks = [b for b in r["Blocks"] if b["Page"] == page]
            assert "Bakery" in [b.get("Text") for b in blocks]
            assert sum(b["BlockType"] == "TABLE" for b in blocks) == 1


def test_a_tiff_with_two_pages(story):
    """Each picture of a TIFF is a page."""
    story.given("a TIFF of two pages")
    with story.when("it is read"):
        r = analyze_document(document("tiff_two"), [])
    with story.then("there are two pages, in order"):
        assert r["DocumentMetadata"]["Pages"] == 2
        assert [b["Text"] for b in r["Blocks"] if b["BlockType"] == "LINE"][::2] == ["Delivery note 1", "Delivery note 2"]


def test_an_empty_picture(story):
    """A white picture is a page without text, as on real Textract."""
    story.given("a white picture")
    with story.when("it is read with every feature"):
        blocks = analyze_document(document("png_blank"), ["TABLES", "FORMS", "LAYOUT"])["Blocks"]
    with story.then("there is a page and nothing on it"):
        assert [b["BlockType"] for b in blocks] == ["PAGE"]


def test_without_the_extra_the_message_says_what_to_install(story, no_ocr):
    """Without the OCR extra a scan is refused, not returned empty."""
    story.given("a machine without the OCR engine")
    for what, data in (("a picture", document("png")), ("a scanned PDF", scan(INVOICE.read_bytes(), 0, "dpi_100"))):
        asked = story.when(f"{what} is analysed", analyze_document, data)
        with story.then("it is refused, naming the extra"):
            assert asked.raised(UnsupportedFormatError, match=r"aws-textract-simulator\[ocr\]")


def test_scans_are_made_the_same_every_time(story):
    """The benchmark's scans can be made again: a seed gives the same picture."""
    story.given("an invoice, and the worst of the scanner settings")
    make = lambda seed: picture(INVOICE.read_bytes(), 0, "worst", seed)[0].tobytes()
    with story.when("it is scanned twice with one seed and once with another"):
        first, again, other = make(3), make(3), make(4)
    with story.then("the two are equal, and the third is not"):
        assert first == again != other
