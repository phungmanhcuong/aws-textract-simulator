"""The benchmark against "convert to PDF with Word, then real Textract" (benchmarks/docx_vs_pdf_textract).

1. Scorer controls: a response that says exactly what the ground truth says scores 100% on every measure, and each
   planted error lowers the measure it touches and no other content measure.
2. Every measure that a round's first run found "simulator better" (round<N>/first_measured.json), for the .docx
   simulator and for the PDF simulator, still is (whole 95% interval above 0), recomputed offline from the stored real
   Textract responses with the current code. The PDF simulator's claims need pdfplumber (the [pdf] extra).

Written as stories (mockkit): Given / When / Then."""
import copy
import importlib.util
import itertools
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

BENCH = Path(__file__).resolve().parent.parent / "benchmarks" / "docx_vs_pdf_textract"
sys.path.insert(0, str(BENCH))
import score  # noqa: E402

DOCS = [(rd.name, n) for rd in score.rounds() for n in score.round_docs(rd)]
IDS = [f"{r}/{n}" for r, n in DOCS]
CONTENT = [k for k, _, group, _ in score.MEASURES if group == "content"]
HAVE_PDF = importlib.util.find_spec("pdfplumber") is not None
pytestmark = [feature("The benchmark"), pytest.mark.skipif(not DOCS, reason="no benchmark documents")]


def truth_response(truth: dict, layer: dict) -> dict:
    """A Textract-shaped response that says exactly what the ground truth says: the printed words with their boxes,
    and on page 1 the headings, list items, tables and checkboxes."""
    ids = (f"id{n}" for n in itertools.count())
    geo = lambda l, t, w, h: {"BoundingBox": {"Width": w, "Height": h, "Left": l, "Top": t}}
    blocks = []
    for pi, page in enumerate(layer["pages"]):
        W, H = page["width"], page["height"]
        blocks.append({"BlockType": "PAGE", "Id": next(ids), "Geometry": geo(0, 0, 1, 1)})
        blocks += [{"BlockType": "WORD", "Id": next(ids), "Text": t, "Geometry": geo(x0 / W, y0 / H, (x1 - x0) / W,
                                                                                    (y1 - y0) / H)}
                   for x0, y0, x1, y1, t in page["words"]]
        if pi:
            continue
        blocks += [{"BlockType": "LAYOUT_SECTION_HEADER", "Id": next(ids), "Text": h["text"], "Geometry": geo(0, 0, 0, 0)}
                   for h in truth.get("headings") or []]
        items = [{"BlockType": "LAYOUT_TEXT", "Id": next(ids), "Text": f"{i.get('label') or ''} {i['text']}".strip(),
                  "Geometry": geo(0, 0, 0, 0)} for i in truth.get("list_items") or []]
        if items:
            blocks.append({"BlockType": "LAYOUT_LIST", "Id": next(ids), "Geometry": geo(0, 0, 0, 0),
                           "Relationships": [{"Type": "CHILD", "Ids": [b["Id"] for b in items]}]})
            blocks += items
        for t in truth.get("tables") or []:
            ncols = max(len(r) for r in t["cells"])
            cells, at = [], {}
            for r, row in enumerate(t["cells"]):
                for c in range(ncols):
                    b = {"BlockType": "CELL", "Id": next(ids), "RowIndex": r + 1, "ColumnIndex": c + 1, "RowSpan": 1,
                         "ColumnSpan": 1, "Text": (row[c] if c < len(row) else "") or "", "Geometry": geo(0, 0, 0, 0)}
                    if r < (t.get("header_rows") or 0):
                        b["EntityTypes"] = ["COLUMN_HEADER"]
                    at[(r, c)] = b["Id"]
                    cells.append(b)
            merged = [{"BlockType": "MERGED_CELL", "Id": next(ids), "RowIndex": r0 + 1, "ColumnIndex": c0 + 1,
                       "RowSpan": rs, "ColumnSpan": cs, "Geometry": geo(0, 0, 0, 0),
                       "Relationships": [{"Type": "CHILD", "Ids": [at[(i, j)] for i in range(r0, r0 + rs)
                                                                   for j in range(c0, c0 + cs)]}]}
                      for r0, c0, rs, cs in t.get("merges") or [] if rs * cs > 1]
            rels = [{"Type": "CHILD", "Ids": [b["Id"] for b in cells]}]
            if merged:
                rels.append({"Type": "MERGED_CELL", "Ids": [b["Id"] for b in merged]})
            blocks.append({"BlockType": "TABLE", "Id": next(ids), "Geometry": geo(0, 0, 0, 0), "Relationships": rels})
            blocks += cells + merged
        boxes = [c for c in truth.get("checkboxes") or [] if c["in_table"]]
        blocks += [{"BlockType": "SELECTION_ELEMENT", "Id": next(ids), "Geometry": geo(0.1, 0.01 * (k + 1), 0.01, 0.01),
                    "SelectionStatus": "SELECTED" if c["checked"] else "NOT_SELECTED"} for k, c in enumerate(boxes)]
    return {"Blocks": blocks}


def load(doc: tuple):
    rd, name = doc
    truth = json.loads((BENCH / rd / "truth" / f"{name}.truth.json").read_text())
    layer = json.loads((BENCH / rd / "truth" / f"{name}.text.json").read_text())
    return truth, layer


@pytest.mark.parametrize("doc", DOCS, ids=IDS)
def test_truth_scores_full_marks(story, doc):
    """The scorer gives 100% to a response that says what the document says."""
    story.given(f"a response made from the ground truth of {doc[1]}")
    truth, layer = load(doc)
    m = story.when("it is scored", score.measure, truth_response(truth, layer), layer, truth).value
    with story.then("every measure is 100% and no word is out of place"):
        for k in CONTENT + ["page_count", "page_text_f1"]:
            assert m[k] in (None, 1.0), (k, m[k])
        assert m["position_pt"] == pytest.approx(0.0, abs=1e-9)


def _plant(resp: dict, kind: str) -> dict:
    r = copy.deepcopy(resp)
    B = r["Blocks"]
    if kind == "word":
        w = next(b for b in B if b["BlockType"] == "WORD" and score.tokens(b["Text"]))
        w["Text"] += "x"
    elif kind == "table_row":
        cells = {b["Id"]: b for b in B if b["BlockType"] == "CELL"}
        kids = lambda t: [cells[i] for rel in t["Relationships"] if rel["Type"] == "CHILD" for i in rel["Ids"]]
        table = next(t for t in B if t["BlockType"] == "TABLE" and max(c["RowIndex"] for c in kids(t)) >= 3)
        last = max(c["RowIndex"] for c in kids(table))
        drop = {c["Id"] for c in kids(table) if c["RowIndex"] == last}
        r["Blocks"] = [b for b in B if b["Id"] not in drop and not (
            b["BlockType"] == "MERGED_CELL" and drop & set(b["Relationships"][0]["Ids"]))]
    elif kind == "checkbox":
        s = next(b for b in B if b["BlockType"] == "SELECTION_ELEMENT")
        s["SelectionStatus"] = "NOT_SELECTED" if s["SelectionStatus"] == "SELECTED" else "SELECTED"
    elif kind == "heading":
        next(b for b in B if b["BlockType"] == "LAYOUT_SECTION_HEADER")["BlockType"] = "LAYOUT_TEXT"
    elif kind == "list_item":
        lst = next(b for b in B if b["BlockType"] == "LAYOUT_LIST")
        lst["Relationships"][0]["Ids"] = lst["Relationships"][0]["Ids"][1:]
    return r


# planted error -> the measures it may lower; every other content measure must stay at 100%
PLANTS = {"word": ({"text_f1", "number_f1"}, "text_f1"),
          "table_row": ({"cell_f1", "table_shape", "merge_recall"}, "cell_f1"),
          "checkbox": ({"checkbox_state"}, "checkbox_state"),
          "heading": ({"heading_recall", "heading_precision"}, "heading_recall"),
          "list_item": ({"list_recall"}, "list_recall")}


@pytest.mark.parametrize("kind", sorted(PLANTS))
def test_planted_error_lowers_only_its_measure(story, kind):
    """The scorer notices an error, and only where it is."""
    story.given(f"a perfect response with one planted error: {kind}")
    need = {"table_row": "tables", "checkbox": "checkboxes", "heading": "headings", "list_item": "list_items"}.get(kind)
    ok = {"tables": lambda t: len(t["cells"]) >= 3, "checkboxes": lambda c: c.get("in_table")}.get(need, lambda x: True)
    doc = next(d for d in DOCS if not need or any(ok(x) for x in load(d)[0].get(need) or []))
    truth, layer = load(doc)
    m = story.when("it is scored", score.measure, _plant(truth_response(truth, layer), kind), layer, truth).value
    with story.then("its measure is below 100%"):
        may, target = PLANTS[kind]
        assert m[target] < 1.0
    with story.then("every other one is still 100%"):
        for k in CONTENT:
            if k not in may:
                assert m[k] in (None, 1.0), (kind, k, m[k])


@pytest.mark.parametrize("rd", [rd for rd in score.rounds() if (rd / "first_measured.json").exists()],
                         ids=lambda rd: rd.name)
def test_reported_wins_still_hold(story, rd):
    """What the benchmark claims is still true with today's code."""
    story.given(f"the claims of {rd.name}")
    first = json.loads((rd / "first_measured.json").read_text())
    rows = story.when("its documents are scored again", score.score_round, rd, pdf=HAVE_PDF).value
    with story.then("each claim still holds, with its whole 95% interval"):
        for vkey, route in (("verdicts", "simulator"), ("verdicts_pdf", "pdf_simulator")):
            claimed = [k for k, v in (first.get(vkey) or {}).items() if v["verdict"] == "simulator better"]
            if not claimed or (route == "pdf_simulator" and not HAVE_PDF):
                continue
            now = score.verdicts(rows, claimed, route)
            for k in claimed:
                assert now[k]["low"] > 0, (route, k, now[k])
