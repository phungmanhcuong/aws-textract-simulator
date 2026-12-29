"""HTML input: the documents of the benchmark rounds that exist as HTML (Chrome printed them to the PDFs real Textract
read). The HTML simulator is scored against the documents' ground truth; its positions come from a Word-like layout,
not a browser's, so boxes are not compared with real output.

Written as stories (mockkit): Given / When / Then."""
import collections
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

from textract_simulator import UnsupportedFormatError, analyze_document, supported_formats
from textract_simulator.evaluation import structure_errors

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks" / "docx_vs_pdf_textract"
sys.path.insert(0, str(BENCH))
import score  # noqa: E402

pytestmark = feature("HTML documents")

DOCS = [(rd, h) for rd in score.rounds() for h in sorted((rd / "documents").glob("*.html"))]
# measured on the 35 HTML documents of rounds 4-14 (the simulator was developed on them); floors just under the values
# cells: a list of labels and values counts as a table here, as real Textract returns it; the ground truth calls it none
MIN = {"text_f1": 0.99, "cell_f1": 0.97, "tables_found": 1.0, "table_shape": 1.0, "merge_recall": 1.0,
       "header_rows": 1.0, "checkbox_state": 1.0, "heading_recall": 1.0, "heading_precision": 0.92, "list_recall": 1.0,
       "page_count": 0.82, "field_recall": 0.98}


@pytest.fixture(scope="module")
def means():
    return measured([d for d in DOCS if d[0].name != "round17"])


def measured(docs: list) -> dict:
    got = collections.defaultdict(list)
    for rd, h in docs:
        truth = json.loads((rd / "truth" / f"{h.stem}.truth.json").read_text())
        layer = json.loads((rd / "truth" / f"{h.stem}.text.json").read_text())
        m = score.measure(analyze_document(h, response="sync"), layer, truth)
        if truth.get("fields"):
            m.update(score.form_measures(analyze_document(h, score.FORMS, response="sync"), truth))
        for k, v in m.items():
            if v is not None:
                got[k].append(v)
    return {k: sum(v) / len(v) for k, v in got.items()}


def test_the_last_round_is_weaker_on_labels_in_columns(story):
    """Labels and values set in columns of a grid are not all found as form fields in the HTML of round 17 (docs/limits.md)."""
    last = [d for d in DOCS if d[0].name == "round17"]
    story.given(f"the {len(last)} HTML documents of round 17, and what they say")
    with story.when("they are read"):
        got = measured(last)
    with story.then("tables and headings are right, and at least half of the form fields"):
        assert got["table_shape"] == got["heading_recall"] == 1.0 and got["field_recall"] >= 0.5


def test_there_are_html_documents(story):
    """The scores below are measured on enough documents."""
    story.given("the rounds of the benchmark")
    count = story.when("their HTML documents are counted", len, DOCS)
    with story.then("there are at least 35"):
        assert count.value >= 35


@pytest.mark.parametrize("metric", sorted(MIN))
def test_html_against_ground_truth(story, request, metric):
    """What is read from HTML is what the document says."""
    story.given("the HTML documents before round 17, and what they say")
    with story.when("they are read and scored"):
        means = request.getfixturevalue("means")
    with story.then(f"{metric} is at least {MIN[metric]:.0%}"):
        assert means[metric] >= MIN[metric]


@pytest.mark.parametrize("doc", DOCS[::3], ids=lambda d: f"{d[0].name}/{d[1].stem}")
def test_html_response_is_well_formed(story, doc, field_orders):
    """HTML gives a response built like a real one."""
    story.given(f"{doc[1].name}, and the order of fields in real responses")
    with story.when("it is analysed, sync and async"):
        answers = {mode: analyze_document(doc[1], response=mode) for mode in ("sync", "async")}
    with story.then("both answers are well-formed"):
        for mode, resp in answers.items():
            assert structure_errors(resp, async_shape=(mode == "async"), field_orders=field_orders) == []


def test_html_is_recognised_and_the_same_on_every_call(story):
    """HTML is recognised without a file name."""
    story.given("the bytes of an HTML document")
    assert "html" in supported_formats()
    data = DOCS[0][1].read_bytes()
    with story.when("they are analysed without a name"):
        a = analyze_document(data)                      # no file name: recognised from the bytes
    with story.then("the answer is the same as with a name"):
        assert a == analyze_document(data, filename="page.htm")
        assert a["DocumentMetadata"]["Pages"] >= 1
    asked = story.when("plain text is analysed", analyze_document, b"just some text, not a document")
    with story.then("it is not taken for HTML"):
        assert asked.raised(UnsupportedFormatError)


def test_html_structure_of_a_small_page(story):
    """Title, list, table, merged cell and checkbox are found; hidden text is not."""
    story.given("a page with one of each and a hidden paragraph")
    page = b"""<!doctype html><html><head><style>
    @page { size: letter; margin: 0.5in } td, th { border: 1px solid #000; padding: 4px } .h { display: none }
    </style></head><body><h1>Order 1042</h1><p>Ship to: <b>Ann Lee</b></p><p class="h">hidden</p>
    <ol><li>Pack the kettle</li><li>Print the label</li></ol>
    <table><thead><tr><th>Item</th><th>Qty</th></tr></thead>
    <tbody><tr><td>Kettle</td><td>2</td></tr><tr><td colspan="2">Total 2 <input type="checkbox" checked></td></tr>
    </tbody></table></body></html>"""
    with story.when("it is analysed"):
        resp = analyze_document(page, ["FORMS", "TABLES", "LAYOUT"], response="sync")
        kinds = collections.Counter(b["BlockType"] for b in resp["Blocks"])
        text = [b["Text"] for b in resp["Blocks"] if b["BlockType"] == "LINE"]
    with story.then("the visible text is there and the hidden one is not"):
        assert "hidden" not in " ".join(text) and "Order 1042" in text
    with story.then("each part is a block of its kind"):
        assert kinds["TABLE"] == 1 and kinds["CELL"] == 6 and kinds["MERGED_CELL"] == 1
        assert kinds["LAYOUT_TITLE"] == 1 and kinds["LAYOUT_LIST"] == 1 and kinds["SELECTION_ELEMENT"] == 1
    with story.then("the header row and the checked box are marked"):
        header = [b for b in resp["Blocks"] if b["BlockType"] == "CELL" and "COLUMN_HEADER" in (b.get("EntityTypes") or [])]
        assert len(header) == 2
        assert next(b for b in resp["Blocks"] if b["BlockType"] == "SELECTION_ELEMENT")["SelectionStatus"] == "SELECTED"
