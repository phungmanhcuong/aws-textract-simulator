"""Well-formedness, response shapes, feature switches, format detection, and the expected content of the samples.

Written as stories (mockkit): Given / When / Then."""
import collections
import copy
import json

import pytest
from conftest import DOCS, doc_path
from mockkit.story import feature

from textract_simulator import (
    UnsupportedFormatError,
    analyze_document,
    analyze_docx,
    detect_document_text,
    paginate,
    supported_formats,
)
from textract_simulator.evaluation import norm, structure_errors

pytestmark = feature("The structure of a response")


@pytest.mark.parametrize("mode", ["async", "sync"])
@pytest.mark.parametrize("name", DOCS)
def test_well_formed_with_real_field_order(story, name, mode, field_orders):
    """Every sample gives a response built like a real one."""
    story.given(f"the sample {name}.docx, and the order of fields in real responses")
    with story.when(f"it is analysed ({mode})"):
        resp = analyze_document(doc_path(name), response=mode)
    with story.then("the response has no structural error"):
        assert structure_errors(resp, async_shape=(mode == "async"), field_orders=field_orders) == []


def test_geometry_like_real(story):
    """Real Textract coordinates are float32 values; only WORD Geometry carries RotationAngle (0.0)."""
    story.given("every sample document")
    import struct
    f32 = lambda v: struct.unpack("<f", struct.pack("<f", v))[0] == v
    with story.when("each is analysed"):
        blocks = {name: analyze_document(doc_path(name), response="sync")["Blocks"] for name in DOCS}
    with story.then("all coordinates are float32, and only words have an angle"):
        assert blocks and all(blocks.values())
        for name in DOCS:
            for b in blocks[name]:
                g = b["Geometry"]
                values = list(g["BoundingBox"].values()) + [v for p in g["Polygon"] for v in p.values()]
                assert all(f32(v) for v in values), (name, b["BlockType"])
                assert list(g) == (["BoundingBox", "Polygon", "RotationAngle"] if b["BlockType"] == "WORD"
                                   else ["BoundingBox", "Polygon"])
                assert g.get("RotationAngle", 0.0) == 0.0


def test_deterministic(story):
    """The same document gives the same response, down to the ids."""
    story.given("an invoice as .docx")
    with story.when("it is read as a file and as bytes"):
        a = analyze_document(doc_path("invoice"))
        b = analyze_document(doc_path("invoice").read_bytes(), filename="invoice.docx")
    with story.then("both responses are the same"):
        assert json.dumps(a) == json.dumps(b)


def test_response_shapes(story):
    """A job's answer and a direct answer have the fields of real ones."""
    story.given("a report as .docx")
    with story.when("it is analysed as a job"):
        a = analyze_document(doc_path("s1_report"))
    with story.then("the fields are those of GetDocumentAnalysis, and blocks name their page"):
        assert list(a) == ["DocumentMetadata", "JobStatus", "Blocks", "AnalyzeDocumentModelVersion", "ResponseMetadata"]
        assert a["JobStatus"] == "SUCCEEDED" and a["AnalyzeDocumentModelVersion"] == "1.0"
        assert all("Page" in b for b in a["Blocks"])
    with story.when("it is analysed directly"):
        s = analyze_document(doc_path("s1_report"), response="sync")
    with story.then("job status and page numbers are not there"):
        assert "JobStatus" not in s and all("Page" not in b for b in s["Blocks"])


def test_feature_switch(story):
    """Only the features asked for are in the answer."""
    story.given("a report with a table")
    kinds = lambda r: {b["BlockType"] for b in r["Blocks"]}
    with story.when("it is analysed with TABLES, with LAYOUT, and for its text only"):
        t, lay = (analyze_document(doc_path("s1_report"), [feature]) for feature in ("TABLES", "LAYOUT"))
        d = detect_document_text(doc_path("s1_report"))
    with story.then("TABLES gives tables and no layout"):
        assert "TABLE" in kinds(t) and not any(k.startswith("LAYOUT_") for k in kinds(t))
    with story.then("LAYOUT gives layout and no tables"):
        assert "LAYOUT_TABLE" in kinds(lay) and not kinds(lay) & {"TABLE", "CELL", "MERGED_CELL", "TABLE_TITLE"}
    with story.then("DetectDocumentText gives pages, lines and words"):
        assert kinds(d) == {"PAGE", "LINE", "WORD"} and "DetectDocumentTextModelVersion" in d
    asked = story.when("QUERIES is asked for without a question", analyze_document, doc_path("s1_report"), ["QUERIES"])
    with story.then("it is refused"):
        assert asked.raised(ValueError, match="queries must be given together with")


def test_paginate(story):
    """A long response is cut into pages as a job's."""
    story.given("a long document")
    resp = analyze_document(doc_path("s3_plain"))
    with story.when("its response is cut"):
        parts = paginate(resp)
    with story.then("no block is lost"):
        assert [b for p in parts for b in p["Blocks"]] == resp["Blocks"]
    with story.then("pages have at most 1000 blocks, and all but the last a token"):
        assert all(len(p["Blocks"]) <= 1000 for p in parts)
        assert all("NextToken" in p for p in parts[:-1]) and "NextToken" not in parts[-1]


def test_format_detection(story):
    """A Word document is recognised from its bytes; damaged images are refused."""
    story.given("an invoice as .docx, and the formats there are, Word and PDF among them")
    assert {"docx", "pdf"} <= set(supported_formats())
    with story.when("its bytes are analysed without a name"):
        got = analyze_document(doc_path("invoice").read_bytes())
    with story.then("they are read as the file is"):
        assert json.dumps(got) == json.dumps(analyze_docx(doc_path("invoice")))
    for what, payload, filename in (("a PNG that is cut off", b"\x89PNG\r\n", None), ("a damaged TIFF", b"abc", "scan.tiff"),
                                    ("a damaged JPEG", b"abc", "photo.jpg"), ("an unknown file", b"abc", None)):
        asked = story.when(f"{what} is analysed", analyze_document, payload, filename=filename)
        with story.then("it is refused"):
            assert asked.raised(UnsupportedFormatError)


def test_must_fail_checks_are_caught(story):
    """The structure check can fail."""
    story.given("a response with a missing block, one with a missing cell, and one with a missing word")
    base = analyze_document(doc_path("s1_report"))
    bad1 = copy.deepcopy(base)
    next(b for b in bad1["Blocks"] if b["BlockType"] == "LINE")["Relationships"][0]["Ids"].append(
        "00000000-0000-4000-8000-000000000000")
    bad2 = copy.deepcopy(base)
    next(b for b in bad2["Blocks"] if b["BlockType"] == "TABLE")["Relationships"][0]["Ids"].pop(5)
    bad3 = copy.deepcopy(base)
    next(b for b in bad3["Blocks"] if b["BlockType"] == "LINE" and len(b["Relationships"][0]["Ids"]) > 1)[
        "Relationships"][0]["Ids"].pop()
    with story.when("each is checked"):
        found = [structure_errors(bad) for bad in (bad1, bad2, bad3)]
    with story.then("each is reported"):
        assert len(found) == 3 and all(found)


@pytest.mark.parametrize("name", ["s1_report", "s2_long_table", "s3_plain", "s4_tables"])
def test_expected_content(story, name, expected):
    """What a person sees in the sample is in the response."""
    story.given(f"{name}.docx and what is expected of it")
    exp = expected[name]
    with story.when("it is analysed"):
        resp = analyze_document(doc_path(name))
    B = {b["Id"]: b for b in resp["Blocks"]}
    lines = " ".join(b["Text"] for b in resp["Blocks"] if b["BlockType"] == "LINE")
    with story.then("text that must be there is, and text that must not is not"):
        assert [s for s in exp["must_contain"] if norm(s) not in norm(lines)] == []
        assert [s for s in exp["must_not_contain"] if s in lines] == []
    with story.then("tables and layout are there as expected"):
        tables = [b for b in resp["Blocks"] if b["BlockType"] == "TABLE"]
        if exp.get("no_tables"):
            assert tables == []
        if "layout" in exp:
            kinds = {b["BlockType"] for b in resp["Blocks"]}
            assert [k for k in exp["layout"] if k not in kinds] == []
    with story.then("titles, footers, headers and types of the tables are right"):
        for tc in exp.get("table_checks", []):
            t = tables[tc["index"]]
            rel = lambda kind: [B[i] for r in t["Relationships"] if r["Type"] == kind for i in r["Ids"]]
            words = lambda blk: " ".join(B[i]["Text"] for r in blk.get("Relationships", []) for i in r["Ids"])
            if "title_block" in tc:
                assert [words(b) for b in rel("TABLE_TITLE")] == [tc["title_block"]]
            if "footer_block" in tc:
                assert [words(b) for b in rel("TABLE_FOOTER")] == [tc["footer_block"]]
            if tc.get("no_title"):
                assert rel("TABLE_TITLE") == []
            if "header_row" in tc:
                hdr = sorted({c["RowIndex"] for c in rel("CHILD") if "COLUMN_HEADER" in (c.get("EntityTypes") or [])})
                assert hdr == ([tc["header_row"]] if tc["header_row"] else [])
            if "type" in tc:
                assert t["EntityTypes"] == [tc["type"]]
    with story.then("plain paragraphs are plain text"):
        for text in exp.get("layout_text", []):
            kinds = [b["BlockType"] for b in resp["Blocks"] if b["BlockType"].startswith("LAYOUT_")
                     and norm(" ".join(B[i]["Text"] for r in b.get("Relationships", []) for i in r["Ids"]
                                       if B[i]["BlockType"] == "LINE")) == norm(text)]
            assert kinds == ["LAYOUT_TEXT"]
    with story.then("a long table repeats its header, and its checkboxes are counted"):
        if "repeated_header" in exp:
            firsts = []
            for t in tables:
                cells = [B[i] for r in t["Relationships"] if r["Type"] == "CHILD" for i in r["Ids"]]
                row1 = sorted((c for c in cells if c["RowIndex"] == 1), key=lambda c: c["ColumnIndex"])
                firsts.append(" ".join(B[i]["Text"] for c in row1 for r in c.get("Relationships", []) for i in r["Ids"]))
            assert len(firsts) > 1 and all(f == exp["repeated_header"] for f in firsts)
            sel = [b for b in resp["Blocks"] if b["BlockType"] == "SELECTION_ELEMENT"]
            assert len(sel) == exp["checkboxes"]["total"]
            assert sum(b["SelectionStatus"] == "SELECTED" for b in sel) == exp["checkboxes"]["selected"]


@pytest.mark.parametrize("name", DOCS)
def test_textract_parsers_load_it(story, name):
    """amazon-textract-textractor and amazon-textract-response-parser (trp) read every simulated response."""
    story.given(f"both libraries, and the response for {name}.docx")
    response_parser = pytest.importorskip("textractor.parsers.response_parser")
    trp = pytest.importorskip("trp")
    resp = analyze_document(doc_path(name))
    with story.when("both read it"):
        doc, tdoc = response_parser.parse(copy.deepcopy(resp)), trp.Document(copy.deepcopy(resp))
    with story.then("textractor finds all pages and text"):
        assert len(doc.pages) == resp["DocumentMetadata"]["Pages"]
        assert len(doc.get_text()) > 0
        pytest.importorskip("pandas")
        assert len(doc.to_markdown()) > 0
    with story.then("trp finds the same pages, and all tables"):
        assert len(tdoc.pages) == len(doc.pages)
        assert sum(len(p.tables) for p in tdoc.pages) == sum(1 for b in resp["Blocks"] if b["BlockType"] == "TABLE")


def test_textractor_reads_the_s1_table(story, expected):
    """The table that textractor reads is the one in the document."""
    story.given("the response for a report with a table")
    response_parser = pytest.importorskip("textractor.parsers.response_parser")
    exp = expected["s1_report"]["tables"][0]
    with story.when("textractor reads it"):
        doc = response_parser.parse(analyze_document(doc_path("s1_report")))
    t = doc.tables[0]
    rows = collections.defaultdict(list)
    for c in sorted(t.table_cells, key=lambda c: (c.row_index, c.col_index)):
        if norm(c.text):
            rows[c.row_index].append(norm(c.text))
    with story.then("rows, title and footer are those of the document"):
        assert [rows[r] for r in sorted(rows)] == exp["rows"]
        assert norm(t.title.text) == exp["title"] and norm(t.footers[0].text) == exp["footer"]
    with story.then("header and summary rows are known"):
        assert {c.row_index for c in t.table_cells if c.is_column_header} == {exp["column_header_row"]}
        assert {c.row_index for c in t.table_cells if c.is_summary} == {exp["summary_row"]}


def test_times_bold_width_table_is_complete(story):
    """Bold Times New Roman has a width for every character; '~' and '}' once raised an IndexError."""
    story.given("the width tables")
    import io

    import docx

    from textract_simulator.core import fonts
    with story.then("each has 95 characters, and O and W have the widths Word uses"):
        assert {len(t) for t in (fonts._HELV, fonts._HELV_B, fonts._TIMES, fonts._TIMES_B)} == {95}
        assert fonts._TIMES_B[ord("O") - 32] == 778 and fonts._TIMES_B[ord("W") - 32] == 1000
    with story.when("a document with '~{total}~' in that font is analysed"):
        d = docx.Document()
        r = d.add_paragraph().add_run("ROW ~{total}~ OK")
        r.bold, r.font.name = True, "Times New Roman"
        buf = io.BytesIO()
        d.save(buf)
        words = [b["Text"] for b in analyze_document(buf.getvalue(), filename="t.docx")["Blocks"] if b["BlockType"] == "WORD"]
    with story.then("its words are read"):
        assert words == ["ROW", "~{total}~", "OK"]


@pytest.mark.parametrize("font,floor", [("arial", 0.93), ("times_new_roman", 0.93), ("aptos", 0.86)])
def test_word_boxes_of_measured_fonts_meet_real_ones(story, font, floor):
    """Specimen pages in Arial, Times New Roman and Aptos: share of WORD boxes with IoU >= 0.75 against real Textract
    output of Word's PDF (the metrics were fitted on these pages; the floors keep them from drifting)."""
    story.given(f"a page in {font}, and what real Textract answered for it")
    import json
    from pathlib import Path
    fix = Path(__file__).resolve().parent / "fixtures" / "fonts"
    sim = [b for b in analyze_document(fix / f"specimen_{font}.docx", response="sync")["Blocks"] if b["BlockType"] == "WORD"]
    real = [b for b in json.loads((fix / f"specimen_{font}.p1.json").read_text())["Blocks"] if b["BlockType"] == "WORD"]
    with story.when("the words of both are matched and their boxes compared"):
        used, good, n = set(), 0, 0
        for s in sim:
            g = s["Geometry"]["BoundingBox"]
            cand = [(abs(r["Geometry"]["BoundingBox"]["Left"] - g["Left"]) * 612 + abs(r["Geometry"]["BoundingBox"]["Top"] - g["Top"]) * 792, i)
                    for i, r in enumerate(real) if r["Text"] == s["Text"] and i not in used]
            if not cand or min(cand)[0] > 8:
                continue
            i = min(cand)[1]
            used.add(i)
            r = real[i]["Geometry"]["BoundingBox"]
            ix = max(0, min(g["Left"] + g["Width"], r["Left"] + r["Width"]) - max(g["Left"], r["Left"]))
            iy = max(0, min(g["Top"] + g["Height"], r["Top"] + r["Height"]) - max(g["Top"], r["Top"]))
            n += 1
            good += ix * iy / (g["Width"] * g["Height"] + r["Width"] * r["Height"] - ix * iy) >= 0.75
    with story.then(f"95% of the words are matched, and {floor:.0%} of their boxes overlap by 75%"):
        assert n >= 0.95 * len(real) and good / n >= floor
