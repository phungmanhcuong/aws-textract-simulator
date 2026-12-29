"""PDF input: well-formed responses, agreement with REAL Textract on the same PDFs, scanned pages through the OCR
function, feature switches and format detection. Needs pdfplumber (pip install -e ".[pdf]").

Written as stories (mockkit): Given / When / Then."""
import collections
import json
from pathlib import Path

import pytest
from mockkit.story import feature

pytest.importorskip("pdfplumber")

from conftest import FIX  # noqa: E402

from textract_simulator import UnsupportedFormatError, analyze_document, supported_formats  # noqa: E402
from textract_simulator.evaluation import agreement, by_page, rates, structure_errors, without_forms  # noqa: E402

pytestmark = feature("PDF documents")

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks" / "docx_vs_pdf_textract"
PDFS = FIX.parent / "pdf"


def _pages(real_dir: Path, name: str) -> list:
    files = sorted(real_dir.glob(f"{name}.p*.json"), key=lambda p: int(p.name.rsplit(".p", 1)[1].split(".")[0]))
    return [by_page(without_forms(json.loads(p.read_text())))[0] for p in files]


# every PDF with real Textract responses: the 10 fixture documents and the benchmark rounds
DOCS = [(p.stem, p, FIX / "real" / "sync") for p in sorted((FIX / "pdf").glob("*.pdf"))]
for rd in sorted(BENCH.glob("round*")):
    DOCS += [(p.stem, p, rd / "real") for p in sorted((rd / "pdf").glob("*.pdf"))
             if (rd / "real" / f"{p.stem}.p1.json").exists()]
IDS = [f"{p.parent.parent.name}/{n}" for n, p, _ in DOCS]

# measured on these 145 PDFs (fixtures and benchmark rounds 1-12: Word, Apple Pages, reportlab, Chrome, PyMuPDF; real
# responses for every page): the floors are the measured values rounded down to whole percent. Where real Textract
# reads a page differently from the document (round 6: a KPI box grid, a delivery note; round 7: a menu without
# tables, KPI cards as one key/value block) the simulator follows the document; multi-column pages under a full-width
# title (rounds 9, 10, 12) it still misreads. Round 12 is the held-out round, measured with the code frozen before it.
# The floors are measured on a fixed set, the 145 PDFs of the fixtures and rounds 1-12, so that only a code change
# can move them; later rounds (form documents, new formats) are checked for well-formed output here and scored in the
# benchmark. Table titles were 72.2% until four table fixes found one more table (71.8%); the same fixes raised table
# shape from 87.0% to 88.4% and cell text from 93.8% to 95.9%.
FLOOR_ROUNDS = {f"round{n}" for n in range(1, 13)}
MIN = {"words": 0.98, "lines": 0.97, "layout": 0.90, "table_shape": 0.88, "table_type": 0.93, "table_title": 0.71,
       "table_footer": 0.88, "cell_text": 0.95, "cell_entities": 0.95, "selection": 1.0,
       "word_box_iou75": 0.98, "line_box_iou75": 0.99, "cell_box_iou75": 0.97, "layout_box_iou75": 0.95,
       "checkbox_box_iou75": 0.99}


@pytest.mark.parametrize("mode", ["async", "sync"])
@pytest.mark.parametrize("doc", DOCS, ids=IDS)
def test_pdf_well_formed_with_real_field_order(story, doc, mode, field_orders):
    """Every PDF gives a response built like a real one."""
    story.given(f"{doc[0]}.pdf, and the order of fields in real responses")
    with story.when(f"it is analysed ({mode})"):
        resp = analyze_document(doc[1], response=mode)
    with story.then("the response has no structural error"):
        assert structure_errors(resp, async_shape=(mode == "async"), field_orders=field_orders) == []


@pytest.fixture(scope="module")
def totals():
    tot, ok, n = collections.Counter(), 0, 0
    for name, pdf, real_dir in DOCS:
        if pdf.parent.parent.parent == BENCH and pdf.parent.parent.name not in FLOOR_ROUNDS:
            continue
        n += 1
        counts, _ = agreement(analyze_document(pdf, response="sync"), _pages(real_dir, name))
        ok += counts.pop("pages_ok")
        tot.update(counts)
    return tot, ok, n


def test_pdf_page_count_matches_real(story, request):
    """Every PDF has as many pages as real Textract counted."""
    story.given("145 PDFs, and real Textract's answer for every page")
    with story.when("they are analysed and compared"):
        _, agree, documents = request.getfixturevalue("totals")
    with story.then("the page counts of all of them agree"):
        assert agree == documents == 145


@pytest.mark.parametrize("metric", sorted(MIN))
def test_pdf_agreement_at_least(story, request, metric):
    """PDFs are read as real Textract reads them, as measured."""
    story.given("145 PDFs, and real Textract's answer for every page")
    with story.when("they are analysed and compared"):
        measured = rates(request.getfixturevalue("totals")[0])
    with story.then(f"{metric} is at least {MIN[metric]:.0%}"):
        assert measured[metric] >= MIN[metric]


def test_pdf_is_a_supported_format(story):
    """A PDF is recognised from its bytes; a damaged image is refused."""
    story.given("the bytes of an invoice")
    assert "pdf" in supported_formats()
    data = (FIX / "pdf" / "invoice.pdf").read_bytes()
    with story.when("they are analysed with and without the file name"):
        a = analyze_document(data)                                   # recognised from its bytes
        b = analyze_document(FIX / "pdf" / "invoice.pdf")
    with story.then("both answers are the same"):
        assert json.dumps(a) == json.dumps(b)
    asked = story.when("a damaged image is analysed", analyze_document, b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    with story.then("it is refused"):
        assert asked.raised(UnsupportedFormatError)


def test_pdf_feature_switch(story):
    """Only the features asked for are in the answer."""
    story.given("a report with a table")
    kinds = lambda r: {b["BlockType"] for b in r["Blocks"]}
    pdf = FIX / "pdf" / "s1_report.pdf"
    with story.when("it is analysed with TABLES, with LAYOUT, and without features"):
        t, lay, none = (analyze_document(pdf, features) for features in (["TABLES"], ["LAYOUT"], []))
    with story.then("TABLES gives tables and no layout"):
        assert "TABLE" in kinds(t) and not any(k.startswith("LAYOUT_") for k in kinds(t))
    with story.then("LAYOUT gives layout and no tables"):
        assert "LAYOUT_TABLE" in kinds(lay) and "TABLE" not in kinds(lay) and "CELL" not in kinds(lay)
    with story.then("without features there are pages, lines and words"):
        assert kinds(none) == {"PAGE", "LINE", "WORD"}


def test_scanned_page_needs_an_ocr_function(no_ocr, story):
    """A scan is not silently read as an empty page."""
    story.given("a scanned PDF, on a machine without the OCR extra")
    asked = story.when("it is analysed without an OCR function", analyze_document, PDFS / "scanned.pdf")
    with story.then("it is refused: it has no text layer"):
        assert asked.raised(UnsupportedFormatError, match="no text layer")


def test_scanned_page_goes_to_the_ocr_function_and_is_merged(story):
    """A page without text is read by the OCR function that was given."""
    story.given("a PDF with a text page and a scanned page, and an OCR function")
    canned = json.loads((FIX / "real" / "sync" / "invoice.p1.json").read_text())
    calls = []

    def ocr(png: bytes) -> dict:
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        calls.append(len(png))
        return canned
    with story.when("it is analysed"):
        resp = analyze_document(PDFS / "mixed.pdf", response="async", ocr_images=ocr)   # page 1 text, page 2 a scan
        pages = by_page(resp)
    with story.then("the function was called once, for the second page"):
        assert len(calls) == 1 and resp["DocumentMetadata"]["Pages"] == 2 and len(pages) == 2
    with story.then("page 2 has the words of the OCR"):
        assert [b["Text"] for b in pages[1] if b["BlockType"] == "WORD"] == \
            [b["Text"] for b in canned["Blocks"] if b["BlockType"] == "WORD"]
    with story.then("blocks name their page, and the response is well-formed"):
        assert all(b["Page"] == 2 for b in pages[1]) and all(b["Page"] == 1 for b in pages[0])
        assert structure_errors(resp, async_shape=True) == []


def test_picture_text_comes_from_the_ocr_function(story):
    """Text inside a picture on a text page is read only through the OCR function, as for .docx."""
    story.given("an OCR function that reads the word Revenue in every picture")
    one_line = {"Blocks": [
        {"BlockType": "PAGE", "Id": "p", "Geometry": {"BoundingBox": {"Left": 0, "Top": 0, "Width": 1, "Height": 1}}},
        {"BlockType": "LINE", "Id": "l", "Text": "Revenue", "Relationships": [{"Type": "CHILD", "Ids": ["w"]}],
         "Geometry": {"BoundingBox": {"Left": 0.1, "Top": 0.1, "Width": 0.3, "Height": 0.1}}},
        {"BlockType": "WORD", "Id": "w", "Text": "Revenue",
         "Geometry": {"BoundingBox": {"Left": 0.1, "Top": 0.1, "Width": 0.3, "Height": 0.1}}}]}
    with story.when("a report with a picture is analysed"):
        resp = analyze_document(FIX / "pdf" / "financial_report.pdf", response="sync", ocr_images=lambda png: one_line)
    with story.then("the figure holds that word"):
        B = {b["Id"]: b for b in resp["Blocks"]}
        figures = [b for b in resp["Blocks"] if b["BlockType"] == "LAYOUT_FIGURE" and b.get("Relationships")]
        assert figures and any(B[i]["Text"] == "Revenue" for f in figures for i in f["Relationships"][0]["Ids"])
