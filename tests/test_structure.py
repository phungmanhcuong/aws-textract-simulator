"""Well-formedness, response shapes, feature switches, format detection, and the expected content of the samples."""
import collections
import copy
import json

import pytest
from conftest import DOCS, doc_path

from textract_simulator import (
    UnsupportedFormatError,
    analyze_document,
    analyze_docx,
    detect_document_text,
    paginate,
    supported_formats,
)
from textract_simulator.evaluation import norm, structure_errors


@pytest.mark.parametrize("mode", ["async", "sync"])
@pytest.mark.parametrize("name", DOCS)
def test_well_formed_with_real_field_order(name, mode, field_orders):
    resp = analyze_document(doc_path(name), response=mode)
    assert structure_errors(resp, async_shape=(mode == "async"), field_orders=field_orders) == []


def test_geometry_like_real():
    """Real Textract coordinates are float32 values; only WORD Geometry carries RotationAngle (0.0)."""
    import struct
    f32 = lambda v: struct.unpack("<f", struct.pack("<f", v))[0] == v
    for name in DOCS:
        for b in analyze_document(doc_path(name), response="sync")["Blocks"]:
            g = b["Geometry"]
            values = list(g["BoundingBox"].values()) + [v for p in g["Polygon"] for v in p.values()]
            assert all(f32(v) for v in values), (name, b["BlockType"])
            assert list(g) == (["BoundingBox", "Polygon", "RotationAngle"] if b["BlockType"] == "WORD"
                               else ["BoundingBox", "Polygon"])
            assert g.get("RotationAngle", 0.0) == 0.0


def test_deterministic():
    a = analyze_document(doc_path("invoice"))
    b = analyze_document(doc_path("invoice").read_bytes(), filename="invoice.docx")
    assert json.dumps(a) == json.dumps(b)


def test_response_shapes():
    a = analyze_document(doc_path("s1_report"))
    assert list(a) == ["DocumentMetadata", "JobStatus", "Blocks", "AnalyzeDocumentModelVersion", "ResponseMetadata"]
    assert a["JobStatus"] == "SUCCEEDED" and a["AnalyzeDocumentModelVersion"] == "1.0"
    assert all("Page" in b for b in a["Blocks"])
    s = analyze_document(doc_path("s1_report"), response="sync")
    assert "JobStatus" not in s and all("Page" not in b for b in s["Blocks"])


def test_feature_switch():
    kinds = lambda r: {b["BlockType"] for b in r["Blocks"]}
    t = analyze_document(doc_path("s1_report"), ["TABLES"])
    assert "TABLE" in kinds(t) and not any(k.startswith("LAYOUT_") for k in kinds(t))
    lay = analyze_document(doc_path("s1_report"), ["LAYOUT"])
    assert "LAYOUT_TABLE" in kinds(lay) and not kinds(lay) & {"TABLE", "CELL", "MERGED_CELL", "TABLE_TITLE"}
    d = detect_document_text(doc_path("s1_report"))
    assert kinds(d) == {"PAGE", "LINE", "WORD"} and "DetectDocumentTextModelVersion" in d
    with pytest.raises(ValueError):
        analyze_document(doc_path("s1_report"), ["QUERIES"])


def test_paginate():
    resp = analyze_document(doc_path("s3_plain"))
    parts = paginate(resp)
    assert [b for p in parts for b in p["Blocks"]] == resp["Blocks"]
    assert all(len(p["Blocks"]) <= 1000 for p in parts)
    assert all("NextToken" in p for p in parts[:-1]) and "NextToken" not in parts[-1]


def test_format_detection():
    assert "docx" in supported_formats()
    data = doc_path("invoice").read_bytes()
    assert json.dumps(analyze_document(data)) == json.dumps(analyze_docx(doc_path("invoice")))
    # images go to Textract; PDF is a format of its own now (tests/test_pdf.py)
    for payload, filename in ((b"\x89PNG\r\n", None), (b"abc", "scan.tiff"), (b"abc", "photo.jpg"), (b"abc", None)):
        with pytest.raises(UnsupportedFormatError):
            analyze_document(payload, filename=filename)
    assert "pdf" in supported_formats()


def test_must_fail_checks_are_caught():
    base = analyze_document(doc_path("s1_report"))
    bad1 = copy.deepcopy(base)
    next(b for b in bad1["Blocks"] if b["BlockType"] == "LINE")["Relationships"][0]["Ids"].append(
        "00000000-0000-4000-8000-000000000000")
    bad2 = copy.deepcopy(base)
    next(b for b in bad2["Blocks"] if b["BlockType"] == "TABLE")["Relationships"][0]["Ids"].pop(5)
    bad3 = copy.deepcopy(base)
    next(b for b in bad3["Blocks"] if b["BlockType"] == "LINE" and len(b["Relationships"][0]["Ids"]) > 1)[
        "Relationships"][0]["Ids"].pop()
    for bad in (bad1, bad2, bad3):
        assert structure_errors(bad)


@pytest.mark.parametrize("name", ["s1_report", "s2_long_table", "s3_plain", "s4_tables"])
def test_expected_content(name, expected):
    exp = expected[name]
    resp = analyze_document(doc_path(name))
    B = {b["Id"]: b for b in resp["Blocks"]}
    lines = " ".join(b["Text"] for b in resp["Blocks"] if b["BlockType"] == "LINE")
    assert [s for s in exp["must_contain"] if norm(s) not in norm(lines)] == []
    assert [s for s in exp["must_not_contain"] if s in lines] == []
    tables = [b for b in resp["Blocks"] if b["BlockType"] == "TABLE"]
    if exp.get("no_tables"):
        assert tables == []
    if "layout" in exp:
        kinds = {b["BlockType"] for b in resp["Blocks"]}
        assert [k for k in exp["layout"] if k not in kinds] == []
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
    for text in exp.get("layout_text", []):
        kinds = [b["BlockType"] for b in resp["Blocks"] if b["BlockType"].startswith("LAYOUT_")
                 and norm(" ".join(B[i]["Text"] for r in b.get("Relationships", []) for i in r["Ids"]
                                   if B[i]["BlockType"] == "LINE")) == norm(text)]
        assert kinds == ["LAYOUT_TEXT"]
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
def test_textract_parsers_load_it(name):
    """amazon-textract-textractor and amazon-textract-response-parser (trp) read every simulated response."""
    response_parser = pytest.importorskip("textractor.parsers.response_parser")
    trp = pytest.importorskip("trp")
    resp = analyze_document(doc_path(name))
    doc = response_parser.parse(copy.deepcopy(resp))
    assert len(doc.pages) == resp["DocumentMetadata"]["Pages"]
    assert len(doc.get_text()) > 0
    pytest.importorskip("pandas")
    assert len(doc.to_markdown()) > 0
    tdoc = trp.Document(copy.deepcopy(resp))
    assert len(tdoc.pages) == len(doc.pages)
    assert sum(len(p.tables) for p in tdoc.pages) == sum(1 for b in resp["Blocks"] if b["BlockType"] == "TABLE")


def test_textractor_reads_the_s1_table(expected):
    response_parser = pytest.importorskip("textractor.parsers.response_parser")
    exp = expected["s1_report"]["tables"][0]
    doc = response_parser.parse(analyze_document(doc_path("s1_report")))
    t = doc.tables[0]
    rows = collections.defaultdict(list)
    for c in sorted(t.table_cells, key=lambda c: (c.row_index, c.col_index)):
        if norm(c.text):
            rows[c.row_index].append(norm(c.text))
    assert [rows[r] for r in sorted(rows)] == exp["rows"]
    assert norm(t.title.text) == exp["title"] and norm(t.footers[0].text) == exp["footer"]
    assert {c.row_index for c in t.table_cells if c.is_column_header} == {exp["column_header_row"]}
    assert {c.row_index for c in t.table_cells if c.is_summary} == {exp["summary_row"]}


def test_times_bold_width_table_is_complete():
    """A '~' or '}' in bold Times New Roman raised IndexError: the bold Times table was two entries short, and every
    width from 'O' on was another character's. The table now equals the widths Word writes to its PDF."""
    import io

    import docx

    from textract_simulator.core import fonts
    assert {len(t) for t in (fonts._HELV, fonts._HELV_B, fonts._TIMES, fonts._TIMES_B)} == {95}
    assert fonts._TIMES_B[ord("O") - 32] == 778 and fonts._TIMES_B[ord("W") - 32] == 1000
    d = docx.Document()
    r = d.add_paragraph().add_run("ROW ~{total}~ OK")
    r.bold, r.font.name = True, "Times New Roman"
    buf = io.BytesIO()
    d.save(buf)
    words = [b["Text"] for b in analyze_document(buf.getvalue(), filename="t.docx")["Blocks"] if b["BlockType"] == "WORD"]
    assert words == ["ROW", "~{total}~", "OK"]


@pytest.mark.parametrize("font,floor", [("arial", 0.93), ("times_new_roman", 0.93), ("aptos", 0.86)])
def test_word_boxes_of_measured_fonts_meet_real_ones(font, floor):
    """Specimen pages in Arial, Times New Roman and Aptos: share of WORD boxes with IoU >= 0.75 against real Textract
    output of Word's PDF (the metrics were fitted on these pages; the floors keep them from drifting)."""
    import json
    from pathlib import Path
    fix = Path(__file__).resolve().parent / "fixtures" / "fonts"
    sim = [b for b in analyze_document(fix / f"specimen_{font}.docx", response="sync")["Blocks"] if b["BlockType"] == "WORD"]
    real = [b for b in json.loads((fix / f"specimen_{font}.p1.json").read_text())["Blocks"] if b["BlockType"] == "WORD"]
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
    assert n >= 0.95 * len(real) and good / n >= floor
