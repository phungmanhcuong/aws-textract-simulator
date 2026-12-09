"""structure_errors() must name every kind of damage to a well-formed response: each case breaks one thing in a
simulated response and expects that one message."""
import copy
from pathlib import Path

import pytest

from textract_simulator import analyze_document
from textract_simulator.evaluation import by_page, key_orders, structure_errors, text_of, without_forms

HERE = Path(__file__).resolve().parent
TABLES = HERE / "fixtures" / "docx" / "documents" / "s4_tables.docx"       # has merged cells
INVOICE = HERE.parent / "examples" / "invoice.docx"


@pytest.fixture(scope="module")
def good():
    return analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"])


@pytest.fixture(scope="module")
def merged():
    return analyze_document(TABLES, ["LAYOUT", "TABLES"])


def first(resp, kind, where=lambda b: True):
    return next(b for b in resp["Blocks"] if b["BlockType"] == kind and where(b))


def ids(block, kind="CHILD"):
    return next(r["Ids"] for r in block["Relationships"] if r["Type"] == kind)


def by_id(resp):
    return {b["Id"]: b for b in resp["Blocks"]}


def test_simulated_responses_are_well_formed(good, merged):
    assert structure_errors(good) == [] and structure_errors(merged) == []
    assert any(b["BlockType"] == "MERGED_CELL" for b in merged["Blocks"])
    assert any(b["BlockType"] == "KEY_VALUE_SET" for b in good["Blocks"])


def duplicate_id(r):
    r["Blocks"].append(copy.deepcopy(first(r, "LAYOUT_TEXT")))


def page_count(r):
    r["DocumentMetadata"]["Pages"] += 1


def missing_child(r):
    ids(first(r, "LINE")).append("0000000000-not-a-block")


def box_right_of_page(r):
    first(r, "WORD")["Geometry"]["BoundingBox"]["Left"] = 0.999


def box_negative(r):
    first(r, "LINE")["Geometry"]["BoundingBox"]["Top"] = -0.01


def block_without_page(r):
    del first(r, "WORD")["Page"]


def word_in_two_lines(r):
    lines = [b for b in r["Blocks"] if b["BlockType"] == "LINE"]
    ids(lines[1]).append(ids(lines[0])[0])


def word_in_two_cells(r):
    cells = [b for b in r["Blocks"] if b["BlockType"] == "CELL" and b.get("Relationships")]
    ids(cells[1]).append(ids(cells[0])[0])


def line_on_no_page(r):
    line = first(r, "LINE")
    ids(first(r, "PAGE")).remove(line["Id"])


def page_child_is_a_word(r):
    ids(first(r, "PAGE")).append(first(r, "WORD")["Id"])


def key_without_value(r):
    key = first(r, "KEY_VALUE_SET", lambda b: b["EntityTypes"] == ["KEY"])
    key["Relationships"] = [rel for rel in key["Relationships"] if rel["Type"] != "VALUE"]


def key_set_of_unknown_kind(r):
    first(r, "KEY_VALUE_SET", lambda b: b["EntityTypes"] == ["VALUE"])["EntityTypes"] = ["OTHER"]


def key_child_is_a_line(r):
    key = first(r, "KEY_VALUE_SET", lambda b: b["EntityTypes"] == ["KEY"])
    ids(key).append(first(r, "LINE")["Id"])


def table_cell_twice(r):
    cells = [by_id(r)[i] for i in ids(first(r, "TABLE"))]
    cells[1]["ColumnIndex"] = cells[0]["ColumnIndex"]


def table_with_a_hole(r):
    table = first(r, "TABLE")
    ids(table).pop()


def cell_child_is_a_line(r):
    ids(first(r, "CELL", lambda b: b.get("Relationships"))).append(first(r, "LINE")["Id"])


def layout_child_is_a_word(r):
    ids(first(r, "LAYOUT_TEXT")).append(first(r, "WORD")["Id"])


def merged_cell_span(r):
    first(r, "MERGED_CELL")["ColumnSpan"] += 1


def merged_cell_child_of_another_table(r):
    tables = [b for b in r["Blocks"] if b["BlockType"] == "TABLE"]
    owner = next(t for t in tables if any(rel["Type"] == "MERGED_CELL" for rel in t["Relationships"]))
    other = next(t for t in tables if t is not owner)
    m = by_id(r)[ids(owner, "MERGED_CELL")[0]]
    m["Relationships"][0]["Ids"][0] = ids(other)[0]


INVOICE_CASES = [
    (duplicate_id, "duplicate id "),
    (page_count, "DocumentMetadata.Pages != PAGE blocks"),
    (missing_child, "LINE "),
    (box_right_of_page, "WORD box outside page"),
    (box_negative, "LINE box outside page"),
    (block_without_page, "WORD without Page"),
    (word_in_two_lines, "in 2 LINEs"),
    (word_in_two_cells, "in 2 CELLs"),
    (line_on_no_page, "in 0 PAGEs"),
    (page_child_is_a_word, "PAGE children {'WORD'}"),
    (key_without_value, "KEY without exactly one VALUE and its own words"),
    (key_set_of_unknown_kind, "KEY_VALUE_SET EntityTypes ['OTHER']"),
    (key_child_is_a_line, "KEY_VALUE_SET child that is not a WORD or SELECTION_ELEMENT"),
    (table_cell_twice, "TABLE grid "),
    (table_with_a_hole, "TABLE grid "),
    (cell_child_is_a_line, "CELL children "),
    (layout_child_is_a_word, "LAYOUT_TEXT children "),
]


@pytest.mark.parametrize("damage, message", INVOICE_CASES, ids=[c[0].__name__ for c in INVOICE_CASES])
def test_each_kind_of_damage_is_reported(good, damage, message):
    resp = copy.deepcopy(good)
    damage(resp)
    errors = structure_errors(resp)
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("damage", [merged_cell_span, merged_cell_child_of_another_table], ids=lambda d: d.__name__)
def test_merged_cell_damage_is_reported(merged, damage):
    resp = copy.deepcopy(merged)
    damage(resp)
    assert "MERGED_CELL children do not match its span" in structure_errors(resp)


def test_missing_merged_cell_is_reported_once_as_a_missing_block(merged):
    resp = copy.deepcopy(merged)
    gone = first(resp, "MERGED_CELL")
    resp["Blocks"].remove(gone)
    errors = structure_errors(resp)
    assert errors == [f"TABLE {e.split()[1]} -> missing {gone['Id'][:8]}" for e in errors] and len(errors) == 1


def test_list_children_must_be_text_regions():
    resp = analyze_document(HERE / "fixtures" / "docx" / "documents" / "meeting_minutes.docx")
    assert structure_errors(resp) == []
    lst = first(resp, "LAYOUT_LIST")
    ids(lst).append(first(resp, "LINE")["Id"])
    assert any(e.startswith("LAYOUT_LIST children ") for e in structure_errors(resp))


def test_sync_shape_has_no_page_field(good):
    sync = analyze_document(INVOICE, ["LAYOUT", "TABLES", "FORMS"], "sync")
    assert structure_errors(sync, async_shape=False) == []
    assert len(structure_errors(sync)) == len(sync["Blocks"])                # read as async: every block lacks Page
    with_page = structure_errors(good, async_shape=False)
    assert len(with_page) == len(good["Blocks"]) and with_page[0] == "PAGE with Page"


def test_field_orders_not_seen_in_real_responses_are_reported(good):
    orders = key_orders([good])
    assert structure_errors(good, field_orders=orders) == []
    resp = copy.deepcopy(good)
    word = first(resp, "WORD")
    word["Geometry"] = dict(reversed(list(word["Geometry"].items())))
    line = first(resp, "LINE")
    line["Text"] = line.pop("Text")                                           # moved to the end
    errors = structure_errors(resp, field_orders=orders)
    assert len(errors) == 2
    assert errors[0].startswith("LINE field order (") and errors[1].startswith("WORD Geometry fields (")
    assert structure_errors(resp, field_orders={}) == []                      # no orders known for a type: not checked


def test_without_forms_removes_the_pairs_and_every_link_to_them(good):
    plain = without_forms(good)
    assert plain is not good and good["Blocks"] != plain["Blocks"]
    assert not any(b["BlockType"] == "KEY_VALUE_SET" for b in plain["Blocks"])
    assert structure_errors(plain) == []
    no_forms = analyze_document(INVOICE, ["LAYOUT", "TABLES"])
    assert [(b["BlockType"], b.get("Text")) for b in plain["Blocks"]] == \
        [(b["BlockType"], b.get("Text")) for b in no_forms["Blocks"]]
    assert without_forms(no_forms)["Blocks"] == no_forms["Blocks"]


def test_by_page_and_text_of(good):
    two = analyze_document(HERE / "fixtures" / "docx" / "documents" / "meeting_minutes.docx")
    pages = by_page(two)
    assert len(pages) == 2 and all(p[0]["BlockType"] == "PAGE" for p in pages)
    assert sum(len(p) for p in pages) == len(two["Blocks"])
    assert by_page({"Blocks": [{"BlockType": "WORD"}]}) == []                 # blocks before any PAGE belong to none
    B = by_id(good)
    cell = first(good, "CELL", lambda b: b.get("Relationships"))
    assert text_of(cell, B) == " ".join(B[i]["Text"] for i in ids(cell))
    table = first(good, "TABLE")
    assert text_of(table, B).startswith(text_of(B[ids(table)[0]], B))
    assert text_of({"Relationships": [{"Type": "VALUE", "Ids": ids(cell)}, {"Type": "CHILD", "Ids": ["gone"]}]}, B) == ""
