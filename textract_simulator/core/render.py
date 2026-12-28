"""A page as Markdown, HTML and plain text, and its tables as CSV, written the way Textract Insights writes them (recorded:
tests/fixtures/api/recorded/insights/files)."""
from __future__ import annotations

import csv
import hashlib
import html
import io
import re
from dataclasses import dataclass, field

from .sheet import Bit

ROLE = {"LAYOUT_TITLE": "TITLE", "LAYOUT_HEADER": "HEADER", "LAYOUT_FOOTER": "FOOTER", "LAYOUT_SECTION_HEADER": "SECTION_HEADER",
        "LAYOUT_PAGE_NUMBER": "PAGE_NUMBER", "LAYOUT_LIST": "LIST", "LAYOUT_TEXT": "PARAGRAPH", "LAYOUT_KEY_VALUE": "PARAGRAPH"}


@dataclass
class Element:
    kind: str                       # TEXT, TABLE or FIGURE
    role: str
    box: dict
    text: str
    markdown: str
    html: str
    csv: str = ""
    title: str = ""
    headers: list = field(default_factory=list)
    footers: list = field(default_factory=list)
    id: str = ""


def _pairs(lines: list) -> tuple:
    """(["Label:\\tvalue", ...], where the values begin) of lines that are labels with their values beside them."""
    out: list = []
    start = None
    for i, line in enumerate(lines):
        if i % 2 == 0:
            if not line["Text"].endswith(":") or i + 1 == len(lines):
                return [], None
            a, b = line["Geometry"]["BoundingBox"], lines[i + 1]["Geometry"]["BoundingBox"]
            if abs(a["Top"] - b["Top"]) > 0.6 * a["Height"] or b["Left"] < a["Left"] + a["Width"]:
                return [], None
            start = b["Left"]
            out.append(f"{line['Text']}\t{lines[i + 1]['Text']}")
    return out, start


def _csv(rows: list) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    if rows:
        w.writerow(["", *rows[0]])
        for i, r in enumerate(rows[1:]):
            w.writerow([i, *r])
    return out.getvalue()


def _markdown_table(rows: list) -> str:
    cells = [[c.replace("|", "\\|") for c in r] for r in rows]
    wide = [max(len(r[i]) for r in cells) for i in range(len(cells[0]))]
    wide = [w + (2 if len(cells[0][i]) + 2 > w else 0) if len(cells[0][i]) == w else max(w, len(cells[0][i]) + 2) for i, w in enumerate(wide)]
    line = lambda r: "| " + " | ".join(c.ljust(w) for c, w in zip(r, wide)) + " |"
    return "\n".join([line(cells[0]), "|" + "|".join("-" * (w + 2) for w in wide) + "|", *map(line, cells[1:])])


def _totals(rows: list) -> dict:
    """Row -> width of its label, for the last rows that begin with empty cells ("Subtotal" beside the amounts): the label
    is written in the first column and spans the empty ones."""
    out: dict = {}
    for i in range(len(rows) - 1, 0, -1):
        first = next((c for c, t in enumerate(rows[i]) if t), 0)
        if not 0 < first < len(rows[i]) - 1:
            break
        out[i] = first + 1
        rows[i] = [rows[i][first], *[""] * first, *rows[i][first + 1:]]
    return out


def _html_table(rows: list, heads: int, wide: dict) -> str:
    esc = lambda c: html.escape(c, quote=False)
    out = []
    for i, r in enumerate(rows):
        if i in wide:
            out.append(f'<tr><td colspan="{wide[i]}" >{esc(r[0])}</td>' + "".join(f"<td>{esc(c)}</td>" for c in r[wide[i]:]) + "</tr>")
            continue
        cell = (lambda c: f"<th><b>{esc(c)}</b></th>") if i < heads else (lambda c: f"<td>{esc(c)}</td>")
        out.append("<tr>" + "".join(map(cell, r)) + "</tr>")
    return "<table>" + "\n".join(out) + "</table>"


def elements(blocks: list, seed: str) -> list:
    """The layout elements of a page in reading order."""
    by_id = {b["Id"]: b for b in blocks}
    kids = lambda b, kind="CHILD": [by_id[i] for r in b.get("Relationships") or [] if r["Type"] == kind for i in r["Ids"] if i in by_id]
    words = lambda b: [w for w in kids(b) if w["BlockType"] == "WORD"]
    text_of = lambda b: " ".join(w["Text"] for line in kids(b) for w in (words(line) if line["BlockType"] == "LINE" else [])) \
        or " ".join(w["Text"] for w in words(b))
    tables = [b for b in blocks if b["BlockType"] == "TABLE"]
    inside = {k["Id"] for b in blocks if b["BlockType"] == "LAYOUT_LIST" for k in kids(b)}
    out: list = []
    value_at = None                     # where the values of the "Label:  value" lines just written begin
    for b in blocks:
        kind, box = b["BlockType"], b.get("Geometry", {}).get("BoundingBox")
        lines = [k for k in kids(b) if k["BlockType"] == "LINE"] if kind in ("LAYOUT_TEXT", "LAYOUT_KEY_VALUE") and b["Id"] not in inside else []
        pairs, start = _pairs(lines)
        if pairs or value_at is not None and lines and abs(box["Left"] - value_at) < 0.01:
            more = "\n".join(pairs) if pairs else text_of(b)
            if value_at is not None:                # the next line of the same group, or more of its last value
                last = out[-1]
                last.text += ("\n" if pairs else " ") + more
                x1, y1 = (max(d["Left"] + d["Width"] for d in (last.box, box)), max(d["Top"] + d["Height"] for d in (last.box, box)))
                left, top = min(last.box["Left"], box["Left"]), min(last.box["Top"], box["Top"])
                last.box = {"Left": left, "Top": top, "Width": x1 - left, "Height": y1 - top}
            else:
                out.append(Element("TEXT", "PARAGRAPH", box, more, "", ""))
            out[-1].markdown, out[-1].html = out[-1].text, f"<p>{html.escape(out[-1].text, quote=False)}\n</p>"
            value_at = start if pairs else value_at
            continue
        if kind.startswith("LAYOUT_"):
            value_at = None
        if kind == "LAYOUT_TABLE":
            near = lambda t: abs(t["Geometry"]["BoundingBox"]["Top"] - box["Top"]) + abs(t["Geometry"]["BoundingBox"]["Left"] - box["Left"])
            t = min(tables, key=near, default=None)
            if t is None:
                continue
            grid: dict = {}
            heads = set()
            for c in kids(t):
                if c["BlockType"] == "CELL":
                    grid[(c["RowIndex"], c["ColumnIndex"])] = Bit(words(c)).flat
                    if "COLUMN_HEADER" in (c.get("EntityTypes") or []):
                        heads.add(c["RowIndex"])
            if not grid:
                continue
            nr, nc = max(r for r, _ in grid), max(c for _, c in grid)
            rows = [[grid.get((r, c), "") for c in range(1, nc + 1)] for r in range(1, nr + 1)]
            wide = _totals(rows)
            out.append(Element("TABLE", "", t["Geometry"]["BoundingBox"], "\n".join("\t".join(r) for r in rows), _markdown_table(rows),
                               _html_table(rows, len(heads), wide), _csv(rows), " ".join(text_of(x) for x in kids(t, "TABLE_TITLE")),
                               rows[0] if heads else [], [text_of(x) for x in kids(t, "TABLE_FOOTER")]))
        elif kind == "LAYOUT_FIGURE":
            out.append(Element("FIGURE", "", box, "", "", ""))
        elif kind == "LAYOUT_LIST":
            items = [text_of(k) for k in kids(b)]
            plain = [i.lstrip("\u2022- ") for i in items]
            out.append(Element("TEXT", "LIST", box, "\n".join(plain), "\n".join(f"- {i}" for i in plain),
                               "<ul>" + "".join(f"<li>{html.escape(i, quote=False)}</li>" for i in plain) + "</ul>"))
        elif kind in ROLE and b["Id"] not in inside:
            text = text_of(b)
            if not text:
                continue
            esc = html.escape(text, quote=False)
            if kind == "LAYOUT_HEADER" and re.match(r"[^:]{1,40}: ", text):      # "Order number: 48213" is no heading
                kind = "LAYOUT_TEXT"
            level = {"LAYOUT_TITLE": 1, "LAYOUT_HEADER": 1, "LAYOUT_SECTION_HEADER": 2}.get(kind)
            out.append(Element("TEXT", ROLE[kind], box, text, f"{'#' * level} {text}" if level else text,
                               f"<h{level}>{esc}</h{level}>" if level else f"<p>{esc}</p>"))
    for i, e in enumerate(out):
        e.id = hashlib.md5(f"{seed}:{i}".encode()).hexdigest()
    return out


def join(parts: list, form: str) -> str:
    return "\n\n".join(getattr(e, form) for e in parts if getattr(e, form))
