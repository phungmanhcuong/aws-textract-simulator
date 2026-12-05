#!/usr/bin/env python3
"""Score other open-source parsers on this repository's benchmark documents, with the benchmark's own scorer.

Each tool reads the same PDF (or .docx) as the simulator. Its output is turned into the few Textract blocks the scorer
reads (TABLE / CELL / MERGED_CELL, LAYOUT_TITLE / LAYOUT_SECTION_HEADER, LAYOUT_LIST) and scored against the ground
truth in round<N>/truth. Only structure is scored: these tools do not return word boxes in Textract's form.

    python benchmarks/competitors/run.py TOOL [--rounds 1,2,12] [--timeout 180]   # writes results/TOOL.json
    python benchmarks/competitors/run.py --list

A tool that is not installed, or fails on a document, is recorded as such; nothing is estimated.
"""
from __future__ import annotations

import argparse
import html.parser
import json
import re
import signal
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent / "docx_vs_pdf_textract"))

import score  # noqa: E402

STRUCTURE = ["cell_f1", "tables_found", "table_shape", "merge_recall", "header_rows", "heading_recall",
             "heading_precision", "list_recall"]


# ------------------------------------------------------------------------------------------- common output form
def table(rows: list, header_rows: int = 0, merges: list = (), page: int = 0) -> dict:
    """rows: full grid of cell texts (a merged region has its text at the top-left, "" elsewhere);
    merges: (row, column, row span, column span), 0-based."""
    return {"page": page, "rows": [[(c or "").strip() for c in r] for r in rows], "header_rows": header_rows,
            "merges": [tuple(m) for m in merges]}


def to_response(doc: dict) -> dict:
    """{"pages": n, "tables": [...], "headings": [(page, text)], "list_items": [(page, text)]} -> Textract-shaped."""
    blocks, n = [], [0]

    def new(kind: str, **kw) -> dict:
        n[0] += 1
        b = {"BlockType": kind, "Id": f"b{n[0]}", **kw}
        blocks.append(b)
        return b

    for pi in range(max(1, doc.get("pages") or 1)):
        new("PAGE")
        for t in (x for x in doc.get("tables", []) if x["page"] == pi):
            rows = [r for r in t["rows"]]
            if not rows:
                continue
            nc = max(len(r) for r in rows)
            ids = []
            tb = new("TABLE")
            for ri, r in enumerate(rows):
                for ci in range(nc):
                    text = r[ci] if ci < len(r) else ""
                    c = new("CELL", RowIndex=ri + 1, ColumnIndex=ci + 1, RowSpan=1, ColumnSpan=1, Text=text,
                            EntityTypes=["COLUMN_HEADER"] if ri < t["header_rows"] else [])
                    ids.append(c["Id"])
            tb["Relationships"] = [{"Type": "CHILD", "Ids": ids}]
            mids = [new("MERGED_CELL", RowIndex=r0 + 1, ColumnIndex=c0 + 1, RowSpan=rs, ColumnSpan=cs)["Id"]
                    for r0, c0, rs, cs in t["merges"] if rs * cs > 1]
            if mids:
                tb["Relationships"].append({"Type": "MERGED_CELL", "Ids": mids})
        for p, text in doc.get("headings", []):
            if p == pi and text.strip():
                new("LAYOUT_SECTION_HEADER", Text=text.strip())
        items = [text.strip() for p, text in doc.get("list_items", []) if p == pi and text.strip()]
        if items:
            lst = new("LAYOUT_LIST")
            lst["Relationships"] = [{"Type": "CHILD", "Ids": [new("LAYOUT_TEXT", Text=i)["Id"] for i in items]}]
    return {"Blocks": blocks}


def grid_from_spans(cells: list) -> tuple:
    """cells: (row, col, row span, col span, text, is_header) -> (rows, header_rows, merges)."""
    nr = max((r + rs for r, _, rs, _, _, _ in cells), default=0)
    nc = max((c + cs for _, c, _, cs, _, _ in cells), default=0)
    rows = [[""] * nc for _ in range(nr)]
    head = [False] * nr
    merges = []
    for r, c, rs, cs, text, is_head in cells:
        rows[r][c] = text or ""
        if is_head:
            head[r] = True
        if rs * cs > 1:
            merges.append((r, c, rs, cs))
    nhead = 0
    while nhead < nr and head[nhead]:
        nhead += 1
    return rows, nhead, merges


class _Html(html.parser.HTMLParser):
    """Tables (with spans and <th>), headings and list items out of HTML."""

    def __init__(self):
        super().__init__()
        self.tables, self.headings, self.items = [], [], []
        self._cells, self._row, self._col, self._taken = None, -1, 0, set()
        self._buf, self._cap, self._span, self._depth = None, None, (1, 1, False), 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self._cells, self._row, self._taken = [], -1, set()
        elif tag == "tr" and self._depth == 1:
            self._row += 1
            self._col = 0
        elif tag in ("td", "th") and self._depth == 1:
            while (self._row, self._col) in self._taken:
                self._col += 1
            num = lambda v: int(re.sub(r"\D", "", v or "") or 1)
            self._span = (num(a.get("rowspan")), num(a.get("colspan")), tag == "th")
            self._buf, self._cap = [], "cell"
        elif re.fullmatch(r"h[1-6]", tag) and not self._depth:
            self._buf, self._cap = [], "h"
        elif tag == "li" and not self._depth:
            self._buf, self._cap = [], "li"

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._depth == 1 and self._cap == "cell":
            rs, cs, th = self._span
            self._cells.append((self._row, self._col, rs, cs, " ".join("".join(self._buf).split()), th))
            for i in range(rs):
                for j in range(cs):
                    self._taken.add((self._row + i, self._col + j))
            self._col += cs
            self._buf = self._cap = None
        elif tag == "table":
            if self._depth == 1 and self._cells:
                self.tables.append(grid_from_spans(self._cells))
            self._depth = max(0, self._depth - 1)
        elif re.fullmatch(r"h[1-6]", tag) and self._cap == "h":
            self.headings.append(" ".join("".join(self._buf).split()))
            self._buf = self._cap = None
        elif tag == "li" and self._cap == "li":
            self.items.append(" ".join("".join(self._buf).split()))
            self._buf = self._cap = None

    def handle_data(self, data):
        if self._buf is not None:
            self._buf.append(data)


def from_html(text: str, page: int = 0) -> dict:
    p = _Html()
    p.feed(text)
    return {"tables": [table(r, h, m, page) for r, h, m in p.tables], "headings": [(page, h) for h in p.headings],
            "list_items": [(page, i) for i in p.items]}


def from_markdown(text: str, page: int = 0) -> dict:
    """Pipe tables (the row above the |---| line is the header), # headings, - / * / 1. list items."""
    out = {"tables": [], "headings": [], "list_items": []}
    lines = text.splitlines()
    i = 0
    cells = lambda s: [c.strip().replace("<br>", " ") for c in s.strip().strip("|").split("|")]
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\|?[\s:\-|]+\|?", lines[i + 1].strip() or "x"):
            rows = [cells(ln)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(cells(lines[i]))
                i += 1
            out["tables"].append(table(rows, 1, (), page))
            continue
        m = re.match(r"#{1,6}\s+(.*)", ln)
        if m:
            out["headings"].append((page, re.sub(r"[*_`]", "", m.group(1))))
        else:
            m = re.match(r"(?:[-*+]|\d+[.)])\s+(.*)", ln)
            if m:
                out["list_items"].append((page, re.sub(r"[*_`]", "", m.group(1))))
        i += 1
    return out


def _merge(parts: list, pages: int) -> dict:
    doc = {"pages": pages, "tables": [], "headings": [], "list_items": []}
    for p in parts:
        for k in ("tables", "headings", "list_items"):
            doc[k] += p.get(k, [])
    return doc


# ------------------------------------------------------------------------------------------------------- tools
def t_simulator(path: Path) -> dict:
    from textract_simulator import analyze_document
    return {"response": analyze_document(path, response="sync")}


def t_pdfplumber(path: Path) -> dict:
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        tabs = [table(t.extract(), 0, (), pi) for pi, pg in enumerate(pdf.pages) for t in pg.find_tables()]
        return {"pages": len(pdf.pages), "tables": tabs}


def t_pdfplumber_text(path: Path) -> dict:
    """pdfplumber with the text strategies, its setting for tables without ruling lines."""
    import pdfplumber
    ts = {"vertical_strategy": "text", "horizontal_strategy": "text"}
    with pdfplumber.open(path) as pdf:
        tabs = [table(t.extract(), 0, (), pi) for pi, pg in enumerate(pdf.pages) for t in pg.find_tables(ts)]
        return {"pages": len(pdf.pages), "tables": tabs}


def t_pymupdf(path: Path) -> dict:
    import pymupdf
    doc = pymupdf.open(path)
    tabs = []
    for pi, pg in enumerate(doc):
        for t in pg.find_tables().tables:
            tabs.append(table(t.extract(), 0 if t.header.external else 1, (), pi))
    return {"pages": len(doc), "tables": tabs}


def t_pymupdf4llm(path: Path) -> dict:
    import pymupdf4llm
    chunks = pymupdf4llm.to_markdown(str(path), page_chunks=True)
    return _merge([from_markdown(c["text"], pi) for pi, c in enumerate(chunks)], len(chunks))


def _camelot(path: Path, flavor: str) -> dict:
    import camelot
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages)
    tabs = [table(t.df.values.tolist(), 0, (), t.page - 1) for t in camelot.read_pdf(str(path), pages="all", flavor=flavor)]
    return {"pages": n, "tables": tabs}


def t_camelot_lattice(path: Path) -> dict:
    return _camelot(path, "lattice")


def t_camelot_stream(path: Path) -> dict:
    return _camelot(path, "stream")


def t_tabula(path: Path) -> dict:
    import pdfplumber
    import tabula
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages)
    tabs = []
    for pi in range(n):
        for df in tabula.read_pdf(str(path), pages=pi + 1, multiple_tables=True, pandas_options={"header": None},
                                  silent=True):
            tabs.append(table([["" if str(v) == "nan" else str(v) for v in r] for r in df.values.tolist()], 0, (), pi))
    return {"pages": n, "tables": tabs}


_DOCLING = {}


def t_docling(path: Path) -> dict:
    if "c" not in _DOCLING:
        # CPU and no OCR: the documents have a text layer, and torch's MPS backend crashed on this machine
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
        opts = PdfPipelineOptions()
        opts.do_ocr = False
        opts.accelerator_options = AcceleratorOptions(device=AcceleratorDevice.CPU)
        _DOCLING["c"] = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    conv = _DOCLING["c"]
    d = conv.convert(str(path)).document
    page = lambda item: (item.prov[0].page_no - 1) if getattr(item, "prov", None) else 0
    doc = {"pages": max(1, len(d.pages)), "tables": [], "headings": [], "list_items": []}
    for t in d.tables:
        cells = [(c.start_row_offset_idx, c.start_col_offset_idx, c.row_span, c.col_span, c.text, c.column_header)
                 for c in t.data.table_cells]
        if cells:
            doc["tables"].append(table(*grid_from_spans(cells), page(t)))
    for x in d.texts:
        label = str(getattr(x.label, "value", x.label))
        if label in ("title", "section_header"):
            doc["headings"].append((page(x), x.text))
        elif label == "list_item":
            doc["list_items"].append((page(x), x.text))
    return doc


def _unstructured(elements: list) -> dict:
    doc = {"pages": 1, "tables": [], "headings": [], "list_items": []}
    for e in elements:
        pi = (getattr(e.metadata, "page_number", None) or 1) - 1
        doc["pages"] = max(doc["pages"], pi + 1)
        if e.category == "Table":
            h = getattr(e.metadata, "text_as_html", None)
            if h:
                doc["tables"] += from_html(h, pi)["tables"]
        elif e.category == "Title":
            doc["headings"].append((pi, e.text))
        elif e.category == "ListItem":
            doc["list_items"].append((pi, e.text))
    return doc


def t_unstructured_fast(path: Path) -> dict:
    if path.suffix == ".docx":
        from unstructured.partition.docx import partition_docx
        return _unstructured(partition_docx(filename=str(path), infer_table_structure=True))
    from unstructured.partition.pdf import partition_pdf
    return _unstructured(partition_pdf(filename=str(path), strategy="fast"))


def t_unstructured_hires(path: Path) -> dict:
    from unstructured.partition.pdf import partition_pdf
    return _unstructured(partition_pdf(filename=str(path), strategy="hi_res", infer_table_structure=True))


def t_mammoth(path: Path) -> dict:
    import mammoth
    with open(path, "rb") as f:
        d = from_html(mammoth.convert_to_html(f).value)
    d["pages"] = 1
    return d


def t_docx2python(path: Path) -> dict:
    """docx2python returns the body as tables of cells; a paragraph outside a table is a 1 x 1 table, left out here."""
    from docx2python import docx2python
    with docx2python(str(path)) as d:
        tabs = [table([[" ".join(" ".join(c).split()) for c in row] for row in t], 0, (), 0) for t in d.body
                if len(t) > 1 or (t and len(t[0]) > 1)]
    return {"pages": 1, "tables": tabs}


_MARKER = {}


def t_marker(path: Path) -> dict:
    from marker.converters.pdf import PdfConverter
    from marker.models import create_model_dict
    from marker.output import text_from_rendered
    conv = _MARKER.setdefault("c", PdfConverter(artifact_dict=create_model_dict()))
    text, _, _ = text_from_rendered(conv(str(path)))
    d = from_markdown(text)
    d["pages"] = 1
    return d


def t_opendataloader(path: Path) -> dict:
    import tempfile

    import opendataloader_pdf
    with tempfile.TemporaryDirectory() as tmp:
        opendataloader_pdf.convert(input_path=[str(path)], output_dir=tmp, format="json")
        data = json.loads(next(Path(tmp).rglob("*.json")).read_text())
    doc = {"pages": data.get("number of pages") or 1, "tables": [], "headings": [], "list_items": []}

    def text(node) -> str:
        if isinstance(node, dict):
            if node.get("content"):
                return node["content"]
            return " ".join(t for k in ("kids", "rows", "cells", "list items") for t in [text(node.get(k))] if t)
        if isinstance(node, list):
            return " ".join(t for t in map(text, node) if t)
        return ""

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
            return
        if not isinstance(node, dict):
            return
        kind, pi = str(node.get("type", "")).lower(), (node.get("page number") or 1) - 1
        if kind == "table":
            cells = [((c.get("row number") or 1) - 1, (c.get("column number") or 1) - 1, c.get("row span") or 1,
                      c.get("column span") or 1, text(c), False)
                     for r in node.get("rows") or [] for c in r.get("cells") or []]
            if cells:
                doc["tables"].append(table(*grid_from_spans(cells), pi))
            return
        if kind == "heading":
            doc["headings"].append((pi, text(node)))
            return
        if kind == "list":
            for it in node.get("list items") or []:
                doc["list_items"].append(((it.get("page number") or pi + 1) - 1, text(it)))
            return
        for k in ("kids", "list items"):
            walk(node.get(k))

    walk(data.get("kids"))
    return doc


TOOLS = {  # name: (function, reads, package, licence)
    "simulator": (t_simulator, ("pdf", "docx"), "aws-textract-simulator", "Apache-2.0"),
    "pdfplumber": (t_pdfplumber, ("pdf",), "pdfplumber", "MIT"),
    "pdfplumber-text": (t_pdfplumber_text, ("pdf",), "pdfplumber", "MIT"),
    "pymupdf": (t_pymupdf, ("pdf",), "pymupdf", "AGPL-3.0"),
    "pymupdf4llm": (t_pymupdf4llm, ("pdf",), "pymupdf4llm", "AGPL-3.0"),
    "camelot-lattice": (t_camelot_lattice, ("pdf",), "camelot-py", "MIT"),
    "camelot-stream": (t_camelot_stream, ("pdf",), "camelot-py", "MIT"),
    "tabula": (t_tabula, ("pdf",), "tabula-py", "MIT"),
    "docling": (t_docling, ("pdf", "docx"), "docling", "MIT"),
    "unstructured-fast": (t_unstructured_fast, ("pdf", "docx"), "unstructured", "Apache-2.0"),
    "unstructured-hires": (t_unstructured_hires, ("pdf",), "unstructured", "Apache-2.0"),
    "opendataloader": (t_opendataloader, ("pdf",), "opendataloader-pdf", "Apache-2.0"),
    "marker": (t_marker, ("pdf",), "marker-pdf", "GPL-3.0"),
    "mammoth": (t_mammoth, ("docx",), "mammoth", "BSD-2-Clause"),
    "docx2python": (t_docx2python, ("docx",), "docx2python", "MIT"),
}


# -------------------------------------------------------------------------------------------------------- run
class _Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise _Timeout()


def run(tool: str, kind: str, rounds: list, timeout: int) -> dict:
    fn = TOOLS[tool][0]
    out = {"tool": tool, "kind": kind, "documents": {}}
    signal.signal(signal.SIGALRM, _alarm)
    for rd in score.rounds():
        if rounds and rd.name[5:] not in rounds:
            continue
        for name in score.round_docs(rd):
            path = rd / ("pdf" if kind == "pdf" else "documents") / f"{name}.{kind}"
            if not path.exists():
                continue
            truth = json.loads((rd / "truth" / f"{name}.truth.json").read_text())
            row = {"round": rd.name}
            t0 = time.perf_counter()
            signal.alarm(timeout)
            try:
                doc = fn(path)
                resp = doc.get("response") or to_response(doc)
                m = {}
                m.update(score.table_measures(resp, truth))
                m.update(score.layout_measures(resp, truth))
                row["measures"] = {k: m.get(k) for k in STRUCTURE}
            except _Timeout:
                row["error"] = f"timeout after {timeout} s"
            except Exception as e:  # noqa: BLE001  (a tool's failure on a document is a result)
                row["error"] = f"{type(e).__name__}: {str(e)[:200]}"
                row["trace"] = traceback.format_exc()[-600:]
            finally:
                signal.alarm(0)
            row["seconds"] = round(time.perf_counter() - t0, 3)
            out["documents"][f"{rd.name}/{name}"] = row
            print(f"{tool:20s} {rd.name}/{name:40s} {row['seconds']:7.2f}s  "
                  + (row.get("error") or " ".join(f"{k[:6]}={v:.2f}" for k, v in row["measures"].items() if v is not None)),
                  flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tool", nargs="?")
    ap.add_argument("--kind", choices=("pdf", "docx"), default="pdf")
    ap.add_argument("--rounds", default="")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list or not a.tool:
        for k, (_, reads, pkg, lic) in TOOLS.items():
            print(f"{k:20s} {'/'.join(reads):9s} {pkg:24s} {lic}")
        return 0
    if a.kind not in TOOLS[a.tool][1]:
        sys.exit(f"{a.tool} does not read .{a.kind}")
    res = run(a.tool, a.kind, [r for r in a.rounds.split(",") if r], a.timeout)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / f"{a.tool}.{a.kind}.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
