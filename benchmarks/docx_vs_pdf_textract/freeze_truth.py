#!/usr/bin/env python3
"""Freeze the ground truth before either route runs. Needs PyMuPDF (pip install -e ".[tools]").

1. The text layer of each PDF of a round (Word's export of a .docx, or a document made straight as PDF: the exact
   printed words per page, with boxes) -> round<N>/truth/<doc>.text.json; with --tuning also for the documents the
   simulator was built on (tests/fixtures/docx/pdf) -> tuning/<doc>.text.json.
2. A check of each generator truth file against its document: every heading, list item and cell text must be printed,
   and merged spans must match the empty cells. For a .docx, table sizes and checkbox states must match the .docx, in
   document order; for an .html document (printed by Chrome), its table count and <input type="checkbox"> states; for
   a document made straight as PDF, the states of its AcroForm checkboxes must match the truth's "widget" checkboxes
   (a drawn checkbox has no object in the PDF to read).

    python benchmarks/docx_vs_pdf_textract/freeze_truth.py round2 [--check-only] [--tuning]
"""
import argparse
import collections
import json
import sys
import zipfile
from pathlib import Path

import docx
import pymupdf
from lxml import etree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from score import FIXTURES, tokens  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
GLYPHS = {"☐": False, "☑": True, "☒": True}


def text_layer(pdf: Path) -> dict:
    with pymupdf.open(pdf) as doc:
        return {"pages": [{"width": p.rect.width, "height": p.rect.height,
                           "words": [[round(w[0], 2), round(w[1], 2), round(w[2], 2), round(w[3], 2), w[4]]
                                     for w in p.get_text("words")]} for p in doc]}


def docx_checkboxes(path: Path) -> list:
    """(checked, in_table, kind) of every checkbox in the body, in document order."""
    root = etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    out = []
    for el in root.iter(f"{{{W}}}sdt", f"{{{W}}}t"):
        in_table = any(a.tag == f"{{{W}}}tc" for a in el.iterancestors())
        if el.tag == f"{{{W}}}sdt":
            cb = el.find(f"{{{W}}}sdtPr/{{{W14}}}checkbox")
            if cb is not None:
                c = cb.find(f"{{{W14}}}checked")
                out.append((c is not None and c.get(f"{{{W14}}}val") in ("1", "true"), in_table, "content_control"))
            continue
        inside_cc = any(a.tag == f"{{{W}}}sdt" and a.find(f"{{{W}}}sdtPr/{{{W14}}}checkbox") is not None
                        for a in el.iterancestors())
        if not inside_cc:
            out += [(GLYPHS[ch], in_table, "glyph") for ch in (el.text or "") if ch in GLYPHS]
    return out


def pdf_widgets(pdf: Path) -> list:
    """States of the AcroForm checkbox widgets, page by page, top to bottom."""
    out = []
    with pymupdf.open(pdf) as doc:
        for page in doc:
            ws = [w for w in page.widgets() or [] if w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX]
            out += [w.field_value not in (False, None, "", "Off")
                    for w in sorted(ws, key=lambda w: (round(w.rect.y0), w.rect.x0))]
    return out


def html_facts(path: Path) -> tuple:
    """Number of tables and the states of the <input type="checkbox"> elements, in document order."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        tables, boxes = 0, []

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "table":
                self.tables += 1
            elif tag == "input" and (a.get("type") or "").lower() == "checkbox":
                self.boxes.append("checked" in a)

    p = P()
    p.boxes = []
    p.feed(path.read_text(encoding="utf-8"))
    return p.tables, p.boxes


def check(rd: Path, name: str) -> list:
    truth = json.loads((rd / "truth" / f"{name}.truth.json").read_text())
    layer = json.loads((rd / "truth" / f"{name}.text.json").read_text())
    printed = collections.Counter(t for p in layer["pages"] for w in p["words"] for t in tokens(w[4]))
    problems = []

    def need(what: str, text: str):
        missing = collections.Counter(tokens(text)) - printed
        if missing:
            problems.append(f"{what} {text!r}: not printed {sorted(missing.elements())}")

    for h in truth.get("headings") or []:
        need("heading", h["text"])
    for i in truth.get("list_items") or []:
        need("list item", f"{i.get('label') or ''} {i['text']}")
    path = rd / "documents" / f"{name}.docx"
    d = docx.Document(path) if path.exists() else None
    if d is not None and len(d.tables) != len(truth.get("tables") or []):
        problems.append(f"tables: document {len(d.tables)}, truth {len(truth.get('tables') or [])}")
    for k, t in enumerate(truth.get("tables") or []):
        for row in t["cells"]:
            for c in row:
                if c:
                    need(f"table {k + 1} cell", c)
        if d is not None and k < len(d.tables):
            rows, cols = len(d.tables[k].rows), len(d.tables[k].columns)
            tr, tc = len(t["cells"]), max(len(r) for r in t["cells"])
            if (rows, cols) != (tr, tc):
                problems.append(f"table {k + 1}: document {rows}x{cols}, truth {tr}x{tc}")
        for m in t.get("merges") or []:
            r, c, rs, cs = m
            if not (r + rs <= len(t["cells"]) and all(t["cells"][i][j] is None
                                                       for i in range(r, r + rs) for j in range(c, c + cs)
                                                       if (i, j) != (r, c))):
                problems.append(f"table {k + 1}: merge {m} does not match null cells")
    for f in truth.get("fields") or []:
        need("field label", f["key"])
        if f["kind"] == "text":
            need(f"field {f['key']!r} value", f["value"])
        elif (f["kind"] == "blank") != (f["value"] == "") or \
                (f["kind"] == "checkbox" and f["value"] not in ("SELECTED", "NOT_SELECTED")):
            problems.append(f"field {f['key']!r}: kind {f['kind']} with value {f['value']!r}")
    boxes = [c["checked"] for c in truth.get("checkboxes") or []]
    states = [f["value"] == "SELECTED" for f in truth.get("fields") or [] if f["kind"] == "checkbox"]
    if states and len(states) == len(boxes) and states != boxes:
        problems.append("checkbox fields and checkboxes disagree on the states")
    html = rd / "documents" / f"{name}.html"
    if d is None and html.exists():
        n_tables, inputs = html_facts(html)
        if n_tables != len(truth.get("tables") or []):
            problems.append(f"tables: document {n_tables}, truth {len(truth.get('tables') or [])}")
    if d is not None:
        have = docx_checkboxes(path)
        # a truth file without "kind" (rounds with form fields) is checked on state and place only
        typed = all("kind" in c for c in truth.get("checkboxes") or [])
        want = [(c["checked"], c["in_table"]) + ((c["kind"],) if typed else ()) for c in truth.get("checkboxes") or []]
        have = have if typed else [h[:2] for h in have]
    elif html.exists():
        want = [c["checked"] for c in truth.get("checkboxes") or [] if c.get("kind") == "input"]
        have = inputs
    else:
        want = [c["checked"] for c in truth.get("checkboxes") or [] if c.get("kind") == "widget"]
        have = pdf_widgets(rd / "pdf" / f"{name}.pdf")
    if want != have:
        problems.append(f"checkboxes: truth {len(want)} {want[:6]}..., document {len(have)} {have[:6]}...")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("round", help="round folder name, e.g. round2")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--tuning", action="store_true", help="also write the tuning documents' text layers")
    a = ap.parse_args()
    rd = HERE / a.round
    if not a.check_only:
        for pdf in sorted((rd / "pdf").glob("*.pdf")):
            (rd / "truth" / f"{pdf.stem}.text.json").write_text(json.dumps(text_layer(pdf), ensure_ascii=False))
    if a.tuning:
        (HERE / "tuning").mkdir(exist_ok=True)
        for pdf in sorted((FIXTURES / "pdf").glob("*.pdf")):
            (HERE / "tuning" / f"{pdf.stem}.text.json").write_text(json.dumps(text_layer(pdf), ensure_ascii=False))
    total = 0
    for p in sorted((rd / "truth").glob("*.truth.json")):
        name = p.name[:-len(".truth.json")]
        problems = check(rd, name)
        total += len(problems)
        print(f"{name}: {'ok' if not problems else str(len(problems)) + ' problems'}")
        for x in problems:
            print("   ", x)
    print(f"problems: {total}")


if __name__ == "__main__":
    sys.exit(main())
