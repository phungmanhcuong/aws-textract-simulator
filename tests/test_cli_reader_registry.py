"""The command line, the response reader (view), the format registry, realistic confidence and the pytest fixtures."""
import importlib
import json
import os
import sys
from pathlib import Path

import pytest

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

HERE = Path(__file__).resolve().parent
INVOICE = HERE.parent / "examples" / "invoice.docx"
LONG = HERE / "fixtures" / "docx" / "documents" / "s3_plain.docx"


# --- command line -----------------------------------------------------------------------------------------------

def test_cli_writes_the_async_response_to_stdout(capsys):
    assert main([str(INVOICE)]) == 0
    out = capsys.readouterr().out
    resp = json.loads(out)
    assert resp == analyze_document(INVOICE)
    assert resp["JobStatus"] == "SUCCEEDED"
    assert out.count("\n") == 1                                  # no --indent: one line of JSON


def test_cli_output_file_indent_sync_and_no_features(tmp_path, capsys):
    target = tmp_path / "out.json"
    assert main([str(INVOICE), "-o", str(target), "--indent", "2", "--response", "sync", "--features", ""]) == 0
    assert capsys.readouterr().out == ""
    text = target.read_text(encoding="utf-8")
    assert text.startswith('{\n  "')
    resp = json.loads(text)
    assert resp == detect_document_text(INVOICE, "sync")
    assert "JobStatus" not in resp
    assert {b["BlockType"] for b in resp["Blocks"]} == {"PAGE", "LINE", "WORD"}


def test_cli_features_are_split_on_commas_and_trimmed(capsys):
    assert main([str(INVOICE), "--features", " tables , forms "]) == 0
    kinds = {b["BlockType"] for b in json.loads(capsys.readouterr().out)["Blocks"]}
    assert "TABLE" in kinds and "KEY_VALUE_SET" in kinds
    assert not any(k.startswith("LAYOUT_") for k in kinds)


def test_cli_paginate_writes_a_list_of_pages(capsys):
    assert main([str(LONG), "--paginate"]) == 0
    pages = json.loads(capsys.readouterr().out)
    whole = analyze_document(LONG)
    assert pages == paginate(whole)
    assert len(pages) > 1 and all(len(p["Blocks"]) <= 1000 for p in pages)
    assert "NextToken" in pages[0] and "NextToken" not in pages[-1]
    assert [b["Id"] for p in pages for b in p["Blocks"]] == [b["Id"] for b in whole["Blocks"]]


def test_cli_realistic_confidence(capsys):
    assert main([str(INVOICE), "--confidence", "realistic"]) == 0
    resp = json.loads(capsys.readouterr().out)
    assert resp == json.loads(json.dumps(analyze_document(INVOICE, confidence="realistic")))
    assert len({b["Confidence"] for b in resp["Blocks"] if "Confidence" in b}) > 10


def test_cli_number_confidence(capsys):
    assert main([str(INVOICE), "--confidence", "42.5"]) == 0
    resp = json.loads(capsys.readouterr().out)
    assert {b["Confidence"] for b in resp["Blocks"] if "Confidence" in b} == {42.5}


@pytest.mark.parametrize("args, message", [
    (["--confidence", "high"], "could not convert string to float"),
    (["--features", "QUERIES"], "unsupported feature types: ['QUERIES']"),
])
def test_cli_bad_values_exit_2_with_a_message(args, message, capsys):
    assert main([str(INVOICE), *args]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("textract-simulator: ") and message in captured.err


def test_cli_unsupported_format_exits_2(tmp_path, capsys):
    picture = tmp_path / "scan.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert main([str(picture)]) == 2
    assert "read natively by Amazon Textract" in capsys.readouterr().err


def test_python_dash_m_runs_the_command_line(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["textract-simulator", str(INVOICE), "--features", ""])
    monkeypatch.delitem(sys.modules, "textract_simulator.__main__", raising=False)
    with pytest.raises(SystemExit) as stop:
        importlib.import_module("textract_simulator.__main__")         # what `python -m textract_simulator` runs
    assert stop.value.code == 0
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


def test_view_fills_merged_cells_and_renders_checkboxes():
    v = view({"Blocks": TABLE_BLOCKS})
    assert v.tables == [[["Region", "Region"], ["North", "7"], ["[X] Total", "[ ]"]]]
    assert v.lines == ["Region Total", "North 7"] and v.text() == "Region Total\nNorth 7"
    assert v.words == ["Region", "Total", "North", "7"]
    assert v.pages == 1 and v.blocks == TABLE_BLOCKS


def test_view_spanning_cell_repeats_its_text_and_merged_cell_outside_the_grid_is_ignored():
    blocks = [_word("w", "Wide"),
              {"BlockType": "TABLE", "Id": "t", "Relationships": [_child("c"), {"Type": "MERGED_CELL", "Ids": ["m"]}]},
              _cell("c", 1, 1, "w", RowSpan=2, ColumnSpan=2),
              {"BlockType": "MERGED_CELL", "Id": "m", "RowIndex": 3, "ColumnIndex": 3, "Relationships": [_child("c")]}]
    assert view(blocks).tables == [[["Wide", "Wide"], ["Wide", "Wide"]]]


def test_view_accepts_a_response_pages_blocks_and_nothing():
    whole = analyze_document(LONG)
    one, paged, raw = view(whole), view(paginate(whole)), view(whole["Blocks"])
    assert one.lines and one.pages > 1
    for other in (paged, raw, view(iter(whole["Blocks"]))):
        assert (other.lines, other.words, other.tables, other.pages) == (one.lines, one.words, one.tables, one.pages)
    assert one.pages == whole["DocumentMetadata"]["Pages"]
    for empty in (None, [], {}, {"Blocks": None}, [{"Blocks": None}]):
        v = view(empty)
        assert (v.blocks, v.lines, v.tables, v.forms, v.form_pairs, v.pages, v.text()) == ([], [], [], {}, [], 0, "")


def test_view_forms_keep_the_last_of_a_repeated_key_and_form_pairs_keep_all():
    def pair(n, key_word, value_ids):
        return [{"BlockType": "KEY_VALUE_SET", "Id": f"k{n}", "EntityTypes": ["KEY"],
                 "Relationships": [_child(key_word), {"Type": "VALUE", "Ids": [f"v{n}"]}]},
                {"BlockType": "KEY_VALUE_SET", "Id": f"v{n}", "EntityTypes": ["VALUE"],
                 "Relationships": [_child(*value_ids)] if value_ids else None}]
    blocks = [_word("name", "Name:"), _word("a", "Ann"), _word("b", "Bo"), _word("lee", "Lee"), _word("ok", "Agree"),
              {"BlockType": "SELECTION_ELEMENT", "Id": "box", "SelectionStatus": "SELECTED"}]
    blocks += pair(1, "name", ["a"]) + pair(2, "name", ["b", "lee"]) + pair(3, "ok", ["box"]) + pair(4, "lee", [])
    v = view({"Blocks": blocks})
    assert v.form_pairs == [("Name:", "Ann"), ("Name:", "Bo Lee"), ("Agree", "[X]"), ("Lee", "")]
    assert v.forms == {"Name:": "Bo Lee", "Agree": "[X]", "Lee": ""}
    assert v.tables == []


def test_view_reads_the_forms_of_a_simulated_document():
    v = view(analyze_document(INVOICE, ["FORMS"]))
    assert v.form_pairs and dict(v.form_pairs) == v.forms
    assert all(key for key, _ in v.form_pairs)


# --- registry ---------------------------------------------------------------------------------------------------

@pytest.fixture()
def clean_registry(monkeypatch):
    monkeypatch.setattr(registry, "_BY_NAME", dict(registry._BY_NAME))
    monkeypatch.setattr(registry, "_BY_EXT", dict(registry._BY_EXT))


def test_get_format_by_name_or_extension_in_any_case():
    docx = get_format("docx")
    assert docx.name == "docx" and ".docx" in docx.extensions
    assert get_format(".DOCX") is docx and get_format("Docx") is docx
    assert get_format(".htm") is get_format("html") and get_format("PDF").name == "pdf"


def test_get_format_unknown_name_lists_the_registered_ones():
    with pytest.raises(UnsupportedFormatError, match=r"no simulator for format 'odt'; registered: \['docx'"):
        get_format("odt")
    assert issubclass(UnsupportedFormatError, ValueError)


@pytest.mark.parametrize("magic", [b"\x89PNG\r\n\x1a\n", b"II*\x00....", b"MM\x00*....", b"\xff\xd8\xff\xe0JFIF"])
def test_detect_format_refuses_images_by_their_first_bytes(magic):
    with pytest.raises(UnsupportedFormatError, match="PNG/JPEG/TIFF image"):
        detect_format(magic)


@pytest.mark.parametrize("name", ["scan.png", "photo.JPG", "photo.jpeg", "fax.tif", "fax.TIFF"])
def test_detect_format_refuses_image_file_names_whatever_the_bytes(name):
    with pytest.raises(UnsupportedFormatError, match="read natively by Amazon Textract"):
        detect_format(INVOICE.read_bytes(), name)


def test_detect_format_uses_the_name_then_the_bytes():
    data = INVOICE.read_bytes()
    assert detect_format(b"anything", "letter.DOCX").name == "docx"
    assert detect_format(data).name == "docx"
    assert detect_format(data, "upload.bin").name == "docx"          # unknown extension: the bytes decide
    assert detect_format(b"  %PDF-1.7\n").name == "pdf"
    assert detect_format(b"<!doctype html><html><body><p>x</p></body></html>").name == "html"
    with pytest.raises(UnsupportedFormatError, match="unrecognised document format"):
        detect_format(b"plain words", "notes.txt")


def test_docx_is_recognised_by_its_package_contents(tmp_path):
    import io
    import zipfile

    from textract_simulator.formats.docx import sniff
    data = INVOICE.read_bytes()
    assert sniff(data)
    assert not sniff(b"%PDF-1.7") and not sniff(b"")
    assert not sniff(data[:200])                                       # starts like a zip, cut off
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as z:                             # a zip that is not a Word document
        z.writestr("xl/workbook.xml", "<workbook/>")
    assert not sniff(other.getvalue())
    with pytest.raises(UnsupportedFormatError, match="unrecognised document format"):
        detect_format(other.getvalue())
    with pytest.raises(UnsupportedFormatError, match="unrecognised document format"):
        analyze_document(data[:200])


def test_register_format_adds_and_replaces(clean_registry):
    def simulate(data, feats, response, confidence, ocr_images):
        return {"Blocks": [], "Seen": (data, sorted(feats), response, confidence, ocr_images)}
    register_format(FormatSimulator("memo", (".MEMO",), simulate, lambda data: data.startswith(b"MEMO")))
    assert get_format("memo") is get_format(".memo") is detect_format(b"MEMO 1") is detect_format(b"", "a.memo")
    assert registry.supported_formats()["memo"] == ((".MEMO",), "")
    assert analyze_document(b"MEMO 1", ["tables"], "sync", 50)["Seen"] == (b"MEMO 1", ["TABLES"], "sync", 50.0, None)
    assert analyze_document(b"x", format="memo")["Seen"][2] == "async"

    register_format(FormatSimulator("docx", (".docx",), simulate, validation="replaced"))
    assert analyze_document(INVOICE)["Blocks"] == []                       # the replacement answers for .docx
    assert registry.supported_formats()["docx"] == ((".docx",), "replaced")
    with pytest.raises(UnsupportedFormatError):                            # no sniff function: bytes are not matched
        detect_format(INVOICE.read_bytes())


def test_analyze_document_reads_paths_bytes_and_file_objects():
    expected = analyze_document(INVOICE)
    data = INVOICE.read_bytes()
    assert analyze_document(str(INVOICE)) == analyze_document(data) == analyze_document(bytearray(data)) == expected
    with INVOICE.open("rb") as fh:
        assert analyze_document(fh) == expected
    with pytest.raises(ValueError, match='response must be "async" or "sync"'):
        analyze_document(data, response="stream")


# --- realistic confidence ---------------------------------------------------------------------------------------

def test_realistic_confidence_is_the_same_every_time_and_differs_by_block():
    first = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"], confidence="realistic")
    again = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"], confidence="realistic")
    assert first == again
    flat = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"])
    assert [b["Id"] for b in first["Blocks"]] == [b["Id"] for b in flat["Blocks"]]
    values = [b["Confidence"] for b in first["Blocks"] if "Confidence" in b]
    assert len(set(values)) > len(values) // 2
    assert all(0 < v <= 100 for v in values)
    for b in first["Blocks"]:
        if "Confidence" in b:
            curve = QUANTILES.get(b["BlockType"])
            assert curve is None or curve[0] - 1e-3 <= b["Confidence"] <= curve[-1] + 1e-3


def test_realistic_confidence_is_shared_by_a_key_and_its_value():
    resp = analyze_document(INVOICE, ["FORMS"], confidence="realistic")
    by_id = {b["Id"]: b for b in resp["Blocks"]}
    keys = [b for b in resp["Blocks"] if b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["KEY"]]
    assert keys
    for key in keys:
        for rel in key["Relationships"]:
            if rel["Type"] == "VALUE":
                assert [by_id[i]["Confidence"] for i in rel["Ids"]] == [key["Confidence"]] * len(rel["Ids"])
    assert len({k["Confidence"] for k in keys}) > 1


def test_realistic_leaves_other_confidences_and_handles_unknown_types():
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
    out = {b["Id"]: b.get("Confidence") for b in realistic({"Blocks": blocks}, 1.0)["Blocks"]}
    assert out["from-ocr"] == 71.5 and out["no-confidence"] is None
    assert out["simulated"] == _draw("WORD", "simulated") != 1.0
    assert out["new"] == _draw("LAYOUT_TEXT", "new")                   # unknown type: the LAYOUT_TEXT curve
    assert out["value"] == out["key"] == _draw("KEY_VALUE_SET", "key")
    assert out["lone-value"] == 1.0                                    # a VALUE only ever takes its KEY's number


def test_draw_stays_on_the_curve_of_the_block_type():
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


def test_fixtures_replace_the_aws_environment(real_looking_aws_env, textract_simulator, textract_client):
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        assert name not in os.environ
    assert [os.environ[n] for n in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION", "AWS_REGION")] \
        == ["testing", "testing", "us-east-1", "us-east-1"]
    assert textract_client.meta.region_name == "us-east-1"
    signs_with = textract_client._request_signer._credentials       # the dummy values, not a profile or a session token
    assert (signs_with.access_key, signs_with.secret_key, signs_with.token) == ("testing", "testing", None)

    out = textract_client.analyze_document(Document={"Bytes": INVOICE.read_bytes()}, FeatureTypes=["TABLES"])
    assert view(out).tables == view(analyze_document(INVOICE, ["TABLES"], "sync")).tables
    assert [call[0] for call in textract_simulator.calls] == ["AnalyzeDocument"]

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


def test_fixture_teardown_stops_the_simulator_and_restores_the_environment(after_teardown, textract_simulator):
    import botocore.client
    after_teardown["sim"] = textract_simulator
    assert textract_simulator._original is after_teardown["call"]
    assert botocore.client.BaseClient._make_api_call is not after_teardown["call"]
    assert "AWS_PROFILE" not in os.environ and os.environ["AWS_ACCESS_KEY_ID"] == "testing"
