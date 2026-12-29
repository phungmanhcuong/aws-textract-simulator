"""The command line, the response reader (view), the format registry, realistic confidence and the pytest fixtures.

Written as stories (mockkit): Given / When / Then."""
import importlib
import json
import os
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

from textract_simulator import (
    FormatSimulator,
    UnsupportedFormatError,
    analyze_document,
    detect_document_text,
    paginate,
    registry,
    view,
)
from textract_simulator.cli import main
from textract_simulator.core.confidence import _draw, realistic
from textract_simulator.core.confidence_data import QUANTILES
from textract_simulator.registry import detect_format, get_format, register_format

pytestmark = feature("Command line, reader and formats")

HERE = Path(__file__).resolve().parent
INVOICE = HERE.parent / "examples" / "invoice.docx"
LONG = HERE / "fixtures" / "docx" / "documents" / "s3_plain.docx"


# --- command line -----------------------------------------------------------------------------------------------

def test_cli_writes_the_async_response_to_stdout(story, capsys):
    """The command prints the response of a job as one line of JSON."""
    story.given("an invoice as .docx")
    done = story.when("the command reads it", main, [str(INVOICE)])
    with story.then("it succeeds"):
        assert done.value == 0
    with story.then("its output is the response the Python function gives"):
        out = capsys.readouterr().out
        resp = json.loads(out)
        assert resp == analyze_document(INVOICE)
        assert resp["JobStatus"] == "SUCCEEDED"
    with story.then("it is one line"):
        assert out.count("\n") == 1                                  # no --indent: one line of JSON


def test_cli_output_file_indent_sync_and_no_features(story, tmp_path, capsys):
    """Output file, indentation, shape and features are options."""
    story.given("a file to write to")
    target = tmp_path / "out.json"
    done = story.when("the command writes there, indented, as a direct answer without features", main,
                      [str(INVOICE), "-o", str(target), "--indent", "2", "--response", "sync", "--features", ""])
    with story.then("it succeeds and prints nothing"):
        assert done.value == 0
        assert capsys.readouterr().out == ""
    with story.then("the file has indented JSON"):
        text = target.read_text(encoding="utf-8")
        assert text.startswith('{\n  "')
    with story.then("it is the synchronous response with pages, lines and words only"):
        resp = json.loads(text)
        assert resp == detect_document_text(INVOICE, "sync")
        assert "JobStatus" not in resp
        assert {b["BlockType"] for b in resp["Blocks"]} == {"PAGE", "LINE", "WORD"}


def test_cli_features_are_split_on_commas_and_trimmed(story, capsys):
    """Features may be written in lower case with blanks."""
    story.given("an invoice as .docx")
    done = story.when("the features are given as ' tables , forms '", main, [str(INVOICE), "--features", " tables , forms "])
    with story.then("the command succeeds"):
        assert done.value == 0
    with story.then("the answer has those two and no layout"):
        kinds = {b["BlockType"] for b in json.loads(capsys.readouterr().out)["Blocks"]}
        assert "TABLE" in kinds and "KEY_VALUE_SET" in kinds
        assert not any(k.startswith("LAYOUT_") for k in kinds)


def test_cli_paginate_writes_a_list_of_pages(story, capsys):
    """A long response can be written as the pages a job returns."""
    story.given("a long document")
    done = story.when("the command reads it with --paginate", main, [str(LONG), "--paginate"])
    with story.then("it succeeds"):
        assert done.value == 0
    with story.then("its output has the pages of paginate()"):
        pages = json.loads(capsys.readouterr().out)
        whole = analyze_document(LONG)
        assert pages == paginate(whole)
    with story.then("each has at most 1000 blocks, and all but the last a token"):
        assert len(pages) > 1 and all(len(p["Blocks"]) <= 1000 for p in pages)
        assert "NextToken" in pages[0] and "NextToken" not in pages[-1]
    with story.then("together they are the whole response"):
        assert [b["Id"] for p in pages for b in p["Blocks"]] == [b["Id"] for b in whole["Blocks"]]


def test_cli_realistic_confidence(story, capsys):
    """Confidence values can look like real ones."""
    story.given("an invoice as .docx")
    done = story.when("the command reads it with --confidence realistic", main, [str(INVOICE), "--confidence", "realistic"])
    with story.then("it succeeds"):
        assert done.value == 0
    with story.then("the values are those of the Python function, and differ"):
        resp = json.loads(capsys.readouterr().out)
        assert resp == json.loads(json.dumps(analyze_document(INVOICE, confidence="realistic")))
        assert len({b["Confidence"] for b in resp["Blocks"] if "Confidence" in b}) > 10


def test_cli_number_confidence(story, capsys):
    """Confidence can be one number."""
    story.given("an invoice as .docx")
    done = story.when("the command reads it with --confidence 42.5", main, [str(INVOICE), "--confidence", "42.5"])
    with story.then("it succeeds"):
        assert done.value == 0
    with story.then("every block has it"):
        resp = json.loads(capsys.readouterr().out)
        assert {b["Confidence"] for b in resp["Blocks"] if "Confidence" in b} == {42.5}


@pytest.mark.parametrize("args, message", [
    (["--confidence", "high"], "could not convert string to float"),
    (["--features", "QUERIES"], "queries must be given together with"),
], ids=["confidence that is no number", "queries without a question"])
def test_cli_bad_values_exit_2_with_a_message(story, args, message, capsys):
    """A wrong value gives a message instead of a traceback."""
    story.given("an invoice as .docx")
    done = story.when(f"the command gets {' '.join(args)}", main, [str(INVOICE), *args])
    with story.then("it ends with 2"):
        assert done.value == 2
    with story.then("the message is on stderr and says what is wrong"):
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.startswith("textract-simulator: ") and message in captured.err


def test_cli_unsupported_format_exits_2(story, tmp_path, capsys, no_ocr):
    """An image is refused without the OCR extra, and the message says what to install."""
    story.given("a PNG file, on a machine without the OCR extra")
    picture = tmp_path / "scan.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    done = story.when("the command reads it", main, [str(picture)])
    with story.then("it ends with 2 and says so"):
        assert done.value == 2
        assert "aws-textract-simulator[ocr]" in capsys.readouterr().err


def test_python_dash_m_runs_the_command_line(story, monkeypatch, capsys):
    """python -m textract_simulator is the same command."""
    story.given("the arguments of a command line")
    monkeypatch.setattr(sys, "argv", ["textract-simulator", str(INVOICE), "--features", ""])
    monkeypatch.delitem(sys.modules, "textract_simulator.__main__", raising=False)
    with story.when("the module is run"):                                      # as `python -m textract_simulator` does
        with pytest.raises(SystemExit) as stop:                                # not an Exception: `when` lets it through
            importlib.import_module("textract_simulator.__main__")
    with story.then("it ends with 0"):
        assert stop.value.code == 0
    with story.then("the response was printed"):
        assert json.loads(capsys.readouterr().out)["DocumentMetadata"]["Pages"] == 1


# --- reader.view ------------------------------------------------------------------------------------------------

def _word(i, text):
    return {"BlockType": "WORD", "Id": i, "Text": text}


def _child(*ids):
    return {"Type": "CHILD", "Ids": list(ids)}


def _cell(i, row, col, *ids, **span):
    return {"BlockType": "CELL", "Id": i, "RowIndex": row, "ColumnIndex": col, "Relationships": [_child(*ids)], **span}


TABLE_BLOCKS = [
    {"BlockType": "PAGE", "Id": "p"},
    {"BlockType": "LINE", "Id": "l1", "Text": "Region Total"},
    {"BlockType": "LINE", "Id": "l2", "Text": "North 7"},
    _word("w1", "Region"), _word("w2", "Total"), _word("w3", "North"), _word("w4", "7"),
    {"BlockType": "SELECTION_ELEMENT", "Id": "s1", "SelectionStatus": "SELECTED"},
    {"BlockType": "SELECTION_ELEMENT", "Id": "s2", "SelectionStatus": "NOT_SELECTED"},
    {"BlockType": "TABLE", "Id": "t", "Relationships": [
        _child("c11", "c12", "c21", "c22", "c31", "c32", "gone"), {"Type": "MERGED_CELL", "Ids": ["m"]}]},
    _cell("c11", 1, 1, "w1"), _cell("c12", 1, 2),
    _cell("c21", 2, 1, "w3"), _cell("c22", 2, 2, "w4"),
    _cell("c31", 3, 1, "s1", "w2"), _cell("c32", 3, 2, "s2"),
    {"BlockType": "MERGED_CELL", "Id": "m", "RowIndex": 1, "ColumnIndex": 1, "RowSpan": 1, "ColumnSpan": 2,
     "Relationships": [_child("c11", "c12")]},
]


def test_view_fills_merged_cells_and_renders_checkboxes(story):
    """view() gives tables as rows of text."""
    story.given("a table with a merged header and checkboxes")
    with story.when("it is read with view()"):
        v = view({"Blocks": TABLE_BLOCKS})
    with story.then("the merged text is in both cells, and boxes are [X] and [ ]"):
        assert v.tables == [[["Region", "Region"], ["North", "7"], ["[X] Total", "[ ]"]]]
    with story.then("lines, words and pages are there too"):
        assert v.lines == ["Region Total", "North 7"] and v.text() == "Region Total\nNorth 7"
        assert v.words == ["Region", "Total", "North", "7"]
        assert v.pages == 1 and v.blocks == TABLE_BLOCKS


def test_view_spanning_cell_repeats_its_text_and_merged_cell_outside_the_grid_is_ignored(story):
    """A cell over several rows and columns fills all of them."""
    story.given("a cell of 2 by 2, and a merged cell outside the table")
    blocks = [_word("w", "Wide"),
              {"BlockType": "TABLE", "Id": "t", "Relationships": [_child("c"), {"Type": "MERGED_CELL", "Ids": ["m"]}]},
              _cell("c", 1, 1, "w", RowSpan=2, ColumnSpan=2),
              {"BlockType": "MERGED_CELL", "Id": "m", "RowIndex": 3, "ColumnIndex": 3, "Relationships": [_child("c")]}]
    read = story.when("they are read with view()", view, blocks)
    with story.then("all four places have the text and nothing is added"):
        assert read.value.tables == [[["Wide", "Wide"], ["Wide", "Wide"]]]


def test_view_accepts_a_response_pages_blocks_and_nothing(story):
    """view() takes whatever a program has at hand."""
    story.given("a response of several pages")
    whole = analyze_document(LONG)
    with story.when("view() gets the response, its pages, its blocks and an iterator"):
        one, *others = view(whole), view(paginate(whole)), view(whole["Blocks"]), view(iter(whole["Blocks"]))
    with story.then("all give the same"):
        assert one.lines and one.pages > 1 and len(others) == 3
        for other in others:
            assert (other.lines, other.words, other.tables, other.pages) == (one.lines, one.words, one.tables, one.pages)
    with story.then("the page count is that of the document"):
        assert one.pages == whole["DocumentMetadata"]["Pages"]
    with story.when("view() gets nothing, in five ways"):
        views = [view(empty) for empty in (None, [], {}, {"Blocks": None}, [{"Blocks": None}])]
    with story.then("it is an empty view"):
        for v in views:
            assert (v.blocks, v.lines, v.tables, v.forms, v.form_pairs, v.pages, v.text()) == ([], [], [], {}, [], 0, "")


def test_view_forms_keep_the_last_of_a_repeated_key_and_form_pairs_keep_all(story):
    """A form may ask the same twice."""
    story.given("four pairs, two of them with the key Name:")
    def pair(n, key_word, value_ids):
        return [{"BlockType": "KEY_VALUE_SET", "Id": f"k{n}", "EntityTypes": ["KEY"],
                 "Relationships": [_child(key_word), {"Type": "VALUE", "Ids": [f"v{n}"]}]},
                {"BlockType": "KEY_VALUE_SET", "Id": f"v{n}", "EntityTypes": ["VALUE"],
                 "Relationships": [_child(*value_ids)] if value_ids else None}]
    blocks = [_word("name", "Name:"), _word("a", "Ann"), _word("b", "Bo"), _word("lee", "Lee"), _word("ok", "Agree"),
              {"BlockType": "SELECTION_ELEMENT", "Id": "box", "SelectionStatus": "SELECTED"}]
    blocks += pair(1, "name", ["a"]) + pair(2, "name", ["b", "lee"]) + pair(3, "ok", ["box"]) + pair(4, "lee", [])
    with story.when("the form is read with view()"):
        v = view({"Blocks": blocks})
    with story.then("form_pairs has all four, in order"):
        assert v.form_pairs == [("Name:", "Ann"), ("Name:", "Bo Lee"), ("Agree", "[X]"), ("Lee", "")]
    with story.then("forms has the last value of each key"):
        assert v.forms == {"Name:": "Bo Lee", "Agree": "[X]", "Lee": ""}
    with story.then("there are no tables"):
        assert v.tables == []


def test_view_reads_the_forms_of_a_simulated_document(story):
    """view() reads the fields of a real document."""
    story.given("an invoice as .docx")
    with story.when("it is analysed for forms and read with view()"):
        v = view(analyze_document(INVOICE, ["FORMS"]))
    with story.then("it has pairs, each with a key"):
        assert v.form_pairs and dict(v.form_pairs) == v.forms
        assert all(key for key, _ in v.form_pairs)


# --- registry ---------------------------------------------------------------------------------------------------

@pytest.fixture()
def clean_registry(monkeypatch):
    monkeypatch.setattr(registry, "_BY_NAME", dict(registry._BY_NAME))
    monkeypatch.setattr(registry, "_BY_EXT", dict(registry._BY_EXT))


def test_get_format_by_name_or_extension_in_any_case(story):
    """A format is found by its name or file extension."""
    story.given("the formats of the package")
    with story.when("docx, html and pdf are asked for by name and extension, in any case"):
        found = {name: get_format(name) for name in ("docx", ".DOCX", "Docx", ".htm", "html", "PDF")}
    with story.then("docx is found by its name"):
        docx = found["docx"]
        assert docx.name == "docx" and ".docx" in docx.extensions
    with story.then("upper case and extensions work as well"):
        assert found[".DOCX"] is docx and found["Docx"] is docx
        assert found[".htm"] is found["html"] and found["PDF"].name == "pdf"


def test_get_format_unknown_name_lists_the_registered_ones(story):
    """An unknown format is an error that helps."""
    story.given("the formats of the package, without odt")
    asked = story.when("odt is asked for", get_format, "odt")
    with story.then("the message lists the formats there are"):
        assert asked.raised(UnsupportedFormatError, match=r"no simulator for format 'odt'; registered: \['docx'")
    with story.then("it is a ValueError"):
        assert issubclass(UnsupportedFormatError, ValueError)


@pytest.mark.parametrize("magic", [b"\x89PNG\r\n\x1a\n", b"II*\x00....", b"MM\x00*....", b"\xff\xd8\xff\xe0JFIF"],
                         ids=["PNG", "TIFF, little-endian", "TIFF, big-endian", "JPEG"])
def test_detect_format_knows_images_by_their_first_bytes(story, magic):
    """PNG, TIFF and JPEG are recognised without a name."""
    story.given(f"bytes that start with {magic!r}")
    found = story.when("their format is looked for", detect_format, magic)
    with story.then("they are an image"):
        assert found.value.name == "image"


@pytest.mark.parametrize("name", ["scan.png", "photo.JPG", "photo.jpeg", "fax.tif", "fax.TIFF"])
def test_detect_format_knows_images_by_their_names(story, name):
    """The name of an image is enough to know it."""
    story.given(f"a file named {name}")
    found = story.when("its format is looked for", detect_format, INVOICE.read_bytes(), name)
    with story.then("it is an image, whatever its bytes"):
        assert found.value.name == "image"


def test_detect_format_uses_the_name_then_the_bytes(story):
    """The file name decides, then the content."""
    story.given("the bytes of a Word document")
    data = INVOICE.read_bytes()
    named = story.when("other bytes are named letter.DOCX", detect_format, b"anything", "letter.DOCX")
    with story.then("the known extension decides"):
        assert named.value.name == "docx"
    with story.when("there is no name, or one with an unknown extension"):
        found = [detect_format(*given).name for given in (
            (data,), (data, "upload.bin"), (b"  %PDF-1.7\n",), (b"<!doctype html><html><body><p>x</p></body></html>",))]
    with story.then("the bytes decide"):
        assert found == ["docx", "docx", "pdf", "html"]
    text = story.when("the bytes are plain words", detect_format, b"plain words", "notes.txt")
    with story.then("they are refused"):
        assert text.raised(UnsupportedFormatError, match="unrecognised document format")


def test_docx_is_recognised_by_its_package_contents(story, tmp_path):
    """Not every zip file is a Word document."""
    story.given("a Word document")
    import io
    import zipfile

    from textract_simulator.formats.docx import sniff
    data = INVOICE.read_bytes()
    story.given("a zip that holds a spreadsheet instead")
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
    with story.when("both are looked at, and a PDF, nothing, and a zip that is cut off"):
        word, *rest = [sniff(b) for b in (data, other.getvalue(), b"%PDF-1.7", b"", data[:200])]
    with story.then("only the Word document is recognised"):
        assert word and not any(rest) and len(rest) == 4
    for what, call, given in (("the format of the spreadsheet is looked for", detect_format, other.getvalue()),
                              ("the zip that is cut off is analysed", analyze_document, data[:200])):
        asked = story.when(what, call, given)
        with story.then("it is refused"):
            assert asked.raised(UnsupportedFormatError, match="unrecognised document format")


def test_register_format_adds_and_replaces(story, clean_registry):
    """A project can add a format of its own, or replace one."""
    story.given("a function that answers for a format")
    def simulate(data, feats, response, confidence, ocr_images):
        return {"Blocks": [], "Seen": (data, sorted(feats), response, confidence, ocr_images)}
    with story.when("it is registered as memo"):
        register_format(FormatSimulator("memo", (".MEMO",), simulate, lambda data: data.startswith(b"MEMO")))
    with story.then("memo is found by name, extension and bytes"):
        assert get_format("memo") is get_format(".memo") is detect_format(b"MEMO 1") is detect_format(b"", "a.memo")
        assert registry.supported_formats()["memo"] == ((".MEMO",), "")
    with story.then("its function gets the document and the options"):
        assert analyze_document(b"MEMO 1", ["tables"], "sync", 50)["Seen"] == (b"MEMO 1", ["TABLES"], "sync", 50.0, None)
        assert analyze_document(b"x", format="memo")["Seen"][2] == "async"
    with story.when("another one is registered as docx"):
        register_format(FormatSimulator("docx", (".docx",), simulate, validation="replaced"))
    with story.then("it answers for .docx files"):
        assert analyze_document(INVOICE)["Blocks"] == []                       # the replacement answers for .docx
        assert registry.supported_formats()["docx"] == ((".docx",), "replaced")
    asked = story.when("the format is looked for by bytes alone", detect_format, INVOICE.read_bytes())
    with story.then("it is not found: the replacement has no function for the bytes"):
        assert asked.raised(UnsupportedFormatError)


def test_analyze_document_reads_paths_bytes_and_file_objects(story):
    """A document can be given in any of the usual ways."""
    story.given("an invoice")
    expected = analyze_document(INVOICE)
    data = INVOICE.read_bytes()
    with story.when("it is given as text path, bytes, bytearray and open file"):
        with INVOICE.open("rb") as fh:
            got = [analyze_document(given) for given in (str(INVOICE), data, bytearray(data), fh)]
    with story.then("each gives the same response"):
        assert got == [expected] * 4
    asked = story.when("an unknown shape of response is asked for", analyze_document, data, response="stream")
    with story.then("it is refused"):
        assert asked.raised(ValueError, match='response must be "async" or "sync"')


# --- realistic confidence ---------------------------------------------------------------------------------------

def test_realistic_confidence_is_the_same_every_time_and_differs_by_block(story):
    """Realistic values can be compared in a test: they do not change from call to call."""
    story.given("an invoice as .docx")
    with story.when("it is analysed twice with realistic confidence"):
        first = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"], confidence="realistic")
        again = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"], confidence="realistic")
    with story.then("both responses are equal"):
        assert first == again
    with story.then("only the confidence differs from the default response"):
        flat = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"])
        assert [b["Id"] for b in first["Blocks"]] == [b["Id"] for b in flat["Blocks"]]
    with story.then("the values differ from block to block, between 0 and 100"):
        values = [b["Confidence"] for b in first["Blocks"] if "Confidence" in b]
        assert len(set(values)) > len(values) // 2
        assert all(0 < v <= 100 for v in values)
    with story.then("each is in the range real Textract gives for its type"):
        for b in first["Blocks"]:
            if "Confidence" in b:
                curve = QUANTILES.get(b["BlockType"])
                assert curve is None or curve[0] - 1e-3 <= b["Confidence"] <= curve[-1] + 1e-3


def test_realistic_confidence_is_shared_by_a_key_and_its_value(story):
    """A field has one confidence."""
    story.given("an invoice as .docx")
    with story.when("its form fields are read with realistic confidence"):
        resp = analyze_document(INVOICE, ["FORMS"], confidence="realistic")
    by_id = {b["Id"]: b for b in resp["Blocks"]}
    keys = [b for b in resp["Blocks"] if b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["KEY"]]
    with story.then("each value has the number of its key"):
        assert keys
        for key in keys:
            for rel in key["Relationships"]:
                if rel["Type"] == "VALUE":
                    assert [by_id[i]["Confidence"] for i in rel["Ids"]] == [key["Confidence"]] * len(rel["Ids"])
    with story.then("the fields differ from each other"):
        assert len({k["Confidence"] for k in keys}) > 1


def test_realistic_leaves_other_confidences_and_handles_unknown_types(story):
    """Only values the simulator made are replaced."""
    story.given("blocks from OCR, without confidence, simulated, of an unknown type, and a field")
    blocks = [
        {"BlockType": "WORD", "Id": "from-ocr", "Confidence": 71.5},
        {"BlockType": "PAGE", "Id": "no-confidence"},
        {"BlockType": "WORD", "Id": "simulated", "Confidence": 1.0},
        {"BlockType": "SOMETHING_NEW", "Id": "new", "Confidence": 1.0},
        {"BlockType": "KEY_VALUE_SET", "Id": "key", "EntityTypes": ["KEY"], "Confidence": 1.0,
         "Relationships": [{"Type": "CHILD", "Ids": ["simulated"]}, {"Type": "VALUE", "Ids": ["value", "missing"]}]},
        {"BlockType": "KEY_VALUE_SET", "Id": "value", "EntityTypes": ["VALUE"], "Confidence": 1.0},
        {"BlockType": "KEY_VALUE_SET", "Id": "lone-value", "EntityTypes": ["VALUE"], "Confidence": 1.0},
    ]
    with story.when("realistic values are given"):
        out = {b["Id"]: b.get("Confidence") for b in realistic({"Blocks": blocks}, 1.0)["Blocks"]}
    with story.then("those of the OCR, and none, stay"):
        assert out["from-ocr"] == 71.5 and out["no-confidence"] is None
    with story.then("a simulated word is drawn from the values of words"):
        assert out["simulated"] == _draw("WORD", "simulated") != 1.0
    with story.then("an unknown type is treated as text"):
        assert out["new"] == _draw("LAYOUT_TEXT", "new")                   # unknown type: the LAYOUT_TEXT curve
    with story.then("a value takes its key's number, and nothing without a key"):
        assert out["value"] == out["key"] == _draw("KEY_VALUE_SET", "key")
        assert out["lone-value"] == 1.0                                    # a VALUE only ever takes its KEY's number


def test_draw_stays_on_the_curve_of_the_block_type(story):
    """Drawn values are possible values."""
    story.given("the range real Textract gives for each type of block")
    with story.when("200 values of each type are drawn, twice"):
        first, again = ({kind: [_draw(kind, f"{kind}-{n}") for n in range(200)] for kind in QUANTILES} for _ in range(2))
    with story.then("they are in the range of their type"):
        for kind, curve in QUANTILES.items():
            assert min(first[kind]) >= curve[0] - 1e-3 and max(first[kind]) <= curve[-1] + 1e-3
    with story.then("they are the same every time"):
        assert first == again and first


# --- pytest fixtures --------------------------------------------------------------------------------------------

@pytest.fixture()
def real_looking_aws_env(monkeypatch):
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        monkeypatch.setenv(name, "from-the-shell")
    monkeypatch.setenv("AWS_REGION", "eu-west-1")


def test_fixtures_replace_the_aws_environment(story, real_looking_aws_env, textract_simulator, textract_client):
    """A test never uses the profile or credentials of the developer's shell."""
    story.given("a shell with a profile, a session token, an endpoint and another region, and the two fixtures")
    with story.then("profile, session token and endpoint of the shell are gone"):
        for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
            assert name not in os.environ
    with story.then("dummy credentials and a region are there"):
        assert [os.environ[n] for n in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION", "AWS_REGION")] \
            == ["testing", "testing", "us-east-1", "us-east-1"]
    with story.then("the client signs with them"):
        assert textract_client.meta.region_name == "us-east-1"
        signs_with = textract_client._request_signer._credentials       # the dummy values, not a profile or a session token
        assert (signs_with.access_key, signs_with.secret_key, signs_with.token) == ("testing", "testing", None)
    with story.when("a document is analysed through the client"):
        out = textract_client.analyze_document(Document={"Bytes": INVOICE.read_bytes()}, FeatureTypes=["TABLES"])
    with story.then("the answer is the simulator's"):
        assert view(out).tables == view(analyze_document(INVOICE, ["TABLES"], "sync")).tables
        assert [call[0] for call in textract_simulator.calls] == ["AnalyzeDocument"]
    with story.when("the code under test makes a client of its own"):
        boto3 = pytest.importorskip("boto3")
        own = boto3.client("textract").detect_document_text(Document={"Bytes": INVOICE.read_bytes()})
    with story.then("it is answered too"):
        assert own["DocumentMetadata"]["Pages"] == 1
        assert [call[0] for call in textract_simulator.calls] == ["AnalyzeDocument", "DetectDocumentText"]


@pytest.fixture()
def after_teardown(monkeypatch):
    """Set up before the simulator fixture, so its checks run after that fixture's teardown."""
    monkeypatch.setenv("AWS_PROFILE", "work")
    import botocore.client
    seen = {"call": botocore.client.BaseClient._make_api_call}
    yield seen
    assert seen["sim"]._original is None                               # stopped
    assert botocore.client.BaseClient._make_api_call is seen["call"]   # boto3 is as it was


def test_fixture_teardown_stops_the_simulator_and_restores_the_environment(story, after_teardown, textract_simulator):
    """After the test boto3 and the environment are as before (checked by the fixture after_teardown)."""
    story.given("the original boto3, and a running simulator")
    import botocore.client
    after_teardown["sim"] = textract_simulator
    with story.when("the test runs"):
        during = botocore.client.BaseClient._make_api_call
    with story.then("the simulator answers, with dummy credentials"):
        assert textract_simulator._original is after_teardown["call"]
        assert during is not after_teardown["call"]
        assert "AWS_PROFILE" not in os.environ and os.environ["AWS_ACCESS_KEY_ID"] == "testing"
