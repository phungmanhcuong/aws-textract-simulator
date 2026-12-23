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
    with story.then("the command succeeds on an invoice"):
        assert main([str(INVOICE)]) == 0
    with story.when("its output is read"):
        out = capsys.readouterr().out
        resp = json.loads(out)
    with story.then("it is the response the Python function gives"):
        assert resp == analyze_document(INVOICE)
        assert resp["JobStatus"] == "SUCCEEDED"
    with story.then("it is one line"):
        assert out.count("\n") == 1                                  # no --indent: one line of JSON


def test_cli_output_file_indent_sync_and_no_features(story, tmp_path, capsys):
    """Output file, indentation, shape and features are options."""
    story.given("a file to write to")
    target = tmp_path / "out.json"
    with story.then("the command succeeds and prints nothing"):
        assert main([str(INVOICE), "-o", str(target), "--indent", "2", "--response", "sync", "--features", ""]) == 0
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
    with story.then("the command takes ' tables , forms '"):
        assert main([str(INVOICE), "--features", " tables , forms "]) == 0
    with story.then("the answer has those two and no layout"):
        kinds = {b["BlockType"] for b in json.loads(capsys.readouterr().out)["Blocks"]}
        assert "TABLE" in kinds and "KEY_VALUE_SET" in kinds
        assert not any(k.startswith("LAYOUT_") for k in kinds)


def test_cli_paginate_writes_a_list_of_pages(story, capsys):
    """A long response can be written as the pages a job returns."""
    with story.then("the command succeeds on a long document"):
        assert main([str(LONG), "--paginate"]) == 0
    with story.when("the pages are read"):
        pages = json.loads(capsys.readouterr().out)
        whole = analyze_document(LONG)
    with story.then("they are those of paginate()"):
        assert pages == paginate(whole)
    with story.then("each has at most 1000 blocks, and all but the last a token"):
        assert len(pages) > 1 and all(len(p["Blocks"]) <= 1000 for p in pages)
        assert "NextToken" in pages[0] and "NextToken" not in pages[-1]
    with story.then("together they are the whole response"):
        assert [b["Id"] for p in pages for b in p["Blocks"]] == [b["Id"] for b in whole["Blocks"]]


def test_cli_realistic_confidence(story, capsys):
    """Confidence values can look like real ones."""
    with story.then("the command takes --confidence realistic"):
        assert main([str(INVOICE), "--confidence", "realistic"]) == 0
    with story.then("the values are those of the Python function, and differ"):
        resp = json.loads(capsys.readouterr().out)
        assert resp == json.loads(json.dumps(analyze_document(INVOICE, confidence="realistic")))
        assert len({b["Confidence"] for b in resp["Blocks"] if "Confidence" in b}) > 10


def test_cli_number_confidence(story, capsys):
    """Confidence can be one number."""
    with story.then("the command takes --confidence 42.5"):
        assert main([str(INVOICE), "--confidence", "42.5"]) == 0
    with story.then("every block has it"):
        resp = json.loads(capsys.readouterr().out)
        assert {b["Confidence"] for b in resp["Blocks"] if "Confidence" in b} == {42.5}


@pytest.mark.parametrize("args, message", [
    (["--confidence", "high"], "could not convert string to float"),
    (["--features", "QUERIES"], "unsupported feature types: ['QUERIES']"),
])
def test_cli_bad_values_exit_2_with_a_message(story, args, message, capsys):
    """A wrong value gives a message instead of a traceback."""
    with story.then(f"the command ends with 2 for {args}"):
        assert main([str(INVOICE), *args]) == 2
    with story.then("the message is on stderr and says what is wrong"):
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.startswith("textract-simulator: ") and message in captured.err


def test_cli_unsupported_format_exits_2(story, tmp_path, capsys):
    """An image is refused: Textract itself reads images."""
    story.given("a PNG file")
    picture = tmp_path / "scan.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    with story.then("the command ends with 2 and says so"):
        assert main([str(picture)]) == 2
        assert "read natively by Amazon Textract" in capsys.readouterr().err


def test_python_dash_m_runs_the_command_line(story, monkeypatch, capsys):
    """python -m textract_simulator is the same command."""
    story.given("the arguments of a command line")
    monkeypatch.setattr(sys, "argv", ["textract-simulator", str(INVOICE), "--features", ""])
    monkeypatch.delitem(sys.modules, "textract_simulator.__main__", raising=False)
    with story.then("the module runs it and ends with 0"):
        with pytest.raises(SystemExit) as stop:
            importlib.import_module("textract_simulator.__main__")         # what `python -m textract_simulator` runs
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
    with story.then("all four places have the text and nothing is added"):
        assert view(blocks).tables == [[["Wide", "Wide"], ["Wide", "Wide"]]]


def test_view_accepts_a_response_pages_blocks_and_nothing(story):
    """view() takes whatever a program has at hand."""
    story.given("a response of several pages")
    whole = analyze_document(LONG)
    one, paged, raw = view(whole), view(paginate(whole)), view(whole["Blocks"])
    with story.then("the response, its pages, its blocks and an iterator give the same"):
        assert one.lines and one.pages > 1
        for other in (paged, raw, view(iter(whole["Blocks"]))):
            assert (other.lines, other.words, other.tables, other.pages) == (one.lines, one.words, one.tables, one.pages)
    with story.then("the page count is that of the document"):
        assert one.pages == whole["DocumentMetadata"]["Pages"]
    with story.then("nothing gives an empty view"):
        for empty in (None, [], {}, {"Blocks": None}, [{"Blocks": None}]):
            v = view(empty)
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
    v = view({"Blocks": blocks})
    with story.then("form_pairs has all four, in order"):
        assert v.form_pairs == [("Name:", "Ann"), ("Name:", "Bo Lee"), ("Agree", "[X]"), ("Lee", "")]
    with story.then("forms has the last value of each key"):
        assert v.forms == {"Name:": "Bo Lee", "Agree": "[X]", "Lee": ""}
    with story.then("there are no tables"):
        assert v.tables == []


def test_view_reads_the_forms_of_a_simulated_document(story):
    """view() reads the fields of a real document."""
    story.given("an invoice analysed for forms")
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
    with story.then("docx is found by its name"):
        docx = get_format("docx")
        assert docx.name == "docx" and ".docx" in docx.extensions
    with story.then("upper case and extensions work as well"):
        assert get_format(".DOCX") is docx and get_format("Docx") is docx
        assert get_format(".htm") is get_format("html") and get_format("PDF").name == "pdf"


def test_get_format_unknown_name_lists_the_registered_ones(story):
    """An unknown format is an error that helps."""
    with story.then("the message lists the formats there are"):
        with pytest.raises(UnsupportedFormatError, match=r"no simulator for format 'odt'; registered: \['docx'"):
            get_format("odt")
    with story.then("it is a ValueError"):
        assert issubclass(UnsupportedFormatError, ValueError)


@pytest.mark.parametrize("magic", [b"\x89PNG\r\n\x1a\n", b"II*\x00....", b"MM\x00*....", b"\xff\xd8\xff\xe0JFIF"])
def test_detect_format_refuses_images_by_their_first_bytes(story, magic):
    """Images are for Textract, not for the simulator."""
    with story.then(f"bytes that start with {magic!r} are refused"):
        with pytest.raises(UnsupportedFormatError, match="PNG/JPEG/TIFF image"):
            detect_format(magic)


@pytest.mark.parametrize("name", ["scan.png", "photo.JPG", "photo.jpeg", "fax.tif", "fax.TIFF"])
def test_detect_format_refuses_image_file_names_whatever_the_bytes(story, name):
    """The name of an image is enough to refuse it."""
    with story.then(f"{name} is refused, although it holds a Word document"):
        with pytest.raises(UnsupportedFormatError, match="read natively by Amazon Textract"):
            detect_format(INVOICE.read_bytes(), name)


def test_detect_format_uses_the_name_then_the_bytes(story):
    """The file name decides, then the content."""
    story.given("the bytes of a Word document")
    data = INVOICE.read_bytes()
    with story.then("a known extension decides"):
        assert detect_format(b"anything", "letter.DOCX").name == "docx"
    with story.then("without one, the bytes do"):
        assert detect_format(data).name == "docx"
        assert detect_format(data, "upload.bin").name == "docx"          # unknown extension: the bytes decide
        assert detect_format(b"  %PDF-1.7\n").name == "pdf"
        assert detect_format(b"<!doctype html><html><body><p>x</p></body></html>").name == "html"
    with story.then("text without a format is refused"):
        with pytest.raises(UnsupportedFormatError, match="unrecognised document format"):
            detect_format(b"plain words", "notes.txt")


def test_docx_is_recognised_by_its_package_contents(story, tmp_path):
    """Not every zip file is a Word document."""
    story.given("a Word document")
    import io
    import zipfile

    from textract_simulator.formats.docx import sniff
    data = INVOICE.read_bytes()
    with story.then("it is recognised"):
        assert sniff(data)
    with story.then("a PDF, nothing, and a zip that is cut off are not"):
        assert not sniff(b"%PDF-1.7") and not sniff(b"")
        assert not sniff(data[:200])                                       # starts like a zip, cut off
    with story.when("a zip holds a spreadsheet instead"):
        other = io.BytesIO()
        with zipfile.ZipFile(other, "w") as z:                             # a zip that is not a Word document
            z.writestr("xl/workbook.xml", "<workbook/>")
    with story.then("it is not taken for a document"):
        assert not sniff(other.getvalue())
    with story.then("both are refused"):
        with pytest.raises(UnsupportedFormatError, match="unrecognised document format"):
            detect_format(other.getvalue())
        with pytest.raises(UnsupportedFormatError, match="unrecognised document format"):
            analyze_document(data[:200])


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
    with story.then("without a function for the bytes they are not recognised"):
        with pytest.raises(UnsupportedFormatError):                            # no sniff function: bytes are not matched
            detect_format(INVOICE.read_bytes())


def test_analyze_document_reads_paths_bytes_and_file_objects(story):
    """A document can be given in any of the usual ways."""
    story.given("an invoice")
    expected = analyze_document(INVOICE)
    data = INVOICE.read_bytes()
    with story.then("path, bytes and bytearray give the same response"):
        assert analyze_document(str(INVOICE)) == analyze_document(data) == analyze_document(bytearray(data)) == expected
    with story.then("an open file does too"):
        with INVOICE.open("rb") as fh:
            assert analyze_document(fh) == expected
    with story.then("an unknown shape of response is refused"):
        with pytest.raises(ValueError, match='response must be "async" or "sync"'):
            analyze_document(data, response="stream")


# --- realistic confidence ---------------------------------------------------------------------------------------

def test_realistic_confidence_is_the_same_every_time_and_differs_by_block(story):
    """Realistic values can be compared in a test: they do not change from call to call."""
    with story.when("an invoice is analysed twice with realistic confidence"):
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
    story.given("the form fields of an invoice, with realistic confidence")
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
    with story.then("200 values of each type are in its range, and the same every time"):
        for kind, curve in QUANTILES.items():
            draws = [_draw(kind, f"{kind}-{n}") for n in range(200)]
            assert min(draws) >= curve[0] - 1e-3 and max(draws) <= curve[-1] + 1e-3
            assert draws == [_draw(kind, f"{kind}-{n}") for n in range(200)]


# --- pytest fixtures --------------------------------------------------------------------------------------------

@pytest.fixture()
def real_looking_aws_env(monkeypatch):
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        monkeypatch.setenv(name, "from-the-shell")
    monkeypatch.setenv("AWS_REGION", "eu-west-1")


def test_fixtures_replace_the_aws_environment(story, real_looking_aws_env, textract_simulator, textract_client):
    """A test never uses the profile or credentials of the developer's shell."""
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
    with story.then("a client made by the code under test is answered too"):
        boto3 = pytest.importorskip("boto3")
        own = boto3.client("textract")                                     # code under test making its own client
        assert own.detect_document_text(Document={"Bytes": INVOICE.read_bytes()})["DocumentMetadata"]["Pages"] == 1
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
    with story.then("during the test the simulator answers, with dummy credentials"):
        assert textract_simulator._original is after_teardown["call"]
        assert botocore.client.BaseClient._make_api_call is not after_teardown["call"]
        assert "AWS_PROFILE" not in os.environ and os.environ["AWS_ACCESS_KEY_ID"] == "testing"
