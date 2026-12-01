"""Check a Textract-shaped response, and measure how close a simulated response is to REAL Textract output.

Used by the test suite and by tools/real_report.py; also meant for anyone adding a format: collect real responses
for a few documents (tools/run_textract.py) and score the simulator with `agreement()`.
"""
from __future__ import annotations

import collections
import difflib
import re
from typing import Iterable, Optional


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def by_page(resp: dict) -> list:
    """Blocks of a response split by page (blocks after a PAGE block belong to it, as Textract orders them)."""
    pages, cur = [], None
    for b in resp["Blocks"]:
        if b["BlockType"] == "PAGE":
            cur = []
            pages.append(cur)
        if cur is not None:
            cur.append(b)
    return pages


def text_of(b: dict, B: dict) -> str:
    if b.get("Text"):
        return b["Text"]
    parts = []
    for rel in b.get("Relationships") or []:
        if rel["Type"] != "CHILD":
            continue
        for i in rel["Ids"]:
            c = B.get(i)
            if c is not None:
                parts.append(c.get("Text") or text_of(c, B))
    return " ".join(p for p in parts if p)


def key_orders(responses: Iterable[dict]) -> dict:
    """{BlockType: {field-name sequence without "Page"}} seen in (real) responses."""
    seen = collections.defaultdict(set)
    for r in responses:
        for b in r["Blocks"]:
            seen[b["BlockType"]].add(tuple(k for k in b if k != "Page"))
    return seen


def structure_errors(resp: dict, async_shape: bool = True, field_orders: Optional[dict] = None) -> list:
    """Structural problems of a response: ids, relationships, grids, layout children, boxes, Page fields, and
    (when field_orders is given) field sequences not seen in real responses. Empty list = well formed."""
    errs = []
    B = {}
    for b in resp["Blocks"]:
        if b["Id"] in B:
            errs.append(f"duplicate id {b['Id']}")
        B[b["Id"]] = b
    pages = [b for b in resp["Blocks"] if b["BlockType"] == "PAGE"]
    if resp["DocumentMetadata"]["Pages"] != len(pages):
        errs.append("DocumentMetadata.Pages != PAGE blocks")
    for b in resp["Blocks"]:
        for rel in b.get("Relationships") or []:
            for i in rel["Ids"]:
                if i not in B:
                    errs.append(f"{b['BlockType']} {b['Id'][:8]} -> missing {i[:8]}")
        bb = b["Geometry"]["BoundingBox"]
        if not (0 <= bb["Left"] <= 1 and 0 <= bb["Top"] <= 1 and bb["Width"] >= 0 and bb["Height"] >= 0
                and bb["Left"] + bb["Width"] <= 1.000001 and bb["Top"] + bb["Height"] <= 1.000001):
            errs.append(f"{b['BlockType']} box outside page")
        if field_orders is not None:
            keys = tuple(k for k in b if k != "Page")
            if b["BlockType"] in field_orders and keys not in field_orders[b["BlockType"]]:
                errs.append(f"{b['BlockType']} field order {keys}")
        if async_shape != ("Page" in b):
            errs.append(f"{b['BlockType']} {'without' if async_shape else 'with'} Page")
    child_of = collections.defaultdict(list)
    for b in resp["Blocks"]:
        for rel in b.get("Relationships") or []:
            if rel["Type"] == "CHILD":
                for i in rel["Ids"]:
                    child_of[i].append(b)
    for b in resp["Blocks"]:
        t = b["BlockType"]
        parents = [p["BlockType"] for p in child_of.get(b["Id"], [])]
        if t == "WORD":
            if parents.count("LINE") != 1:
                errs.append(f"WORD '{b['Text']}' in {parents.count('LINE')} LINEs")
            if parents.count("CELL") > 1:
                errs.append(f"WORD '{b['Text']}' in {parents.count('CELL')} CELLs")
        if t == "LINE" and parents.count("PAGE") != 1:
            errs.append(f"LINE '{b['Text'][:20]}' in {parents.count('PAGE')} PAGEs")
        if t == "PAGE" and b.get("Relationships"):
            kinds = {B[i]["BlockType"] for i in b["Relationships"][0]["Ids"] if i in B}
            bad = {k for k in kinds if k not in ("LINE", "TABLE") and not k.startswith("LAYOUT_")}
            if bad:
                errs.append(f"PAGE children {bad}")
        if t == "TABLE":
            cells = [B[i] for rel in b["Relationships"] if rel["Type"] == "CHILD" for i in rel["Ids"] if i in B]
            grid = collections.Counter((c["RowIndex"], c["ColumnIndex"]) for c in cells)
            nr = max((c["RowIndex"] for c in cells), default=0)
            nc = max((c["ColumnIndex"] for c in cells), default=0)
            if any(v > 1 for v in grid.values()) or len(grid) != nr * nc:
                errs.append(f"TABLE grid {nr}x{nc} has {len(grid)} distinct cells of {len(cells)}")
            ids = {c["Id"] for c in cells}
            for rel in b["Relationships"]:
                if rel["Type"] == "MERGED_CELL":
                    for mid in rel["Ids"]:
                        m = B.get(mid)
                        if m is None:
                            continue
                        kids = m["Relationships"][0]["Ids"]
                        if not set(kids) <= ids or len(kids) != m["RowSpan"] * m["ColumnSpan"]:
                            errs.append("MERGED_CELL children do not match its span")
        if t == "CELL":
            kinds = {B[i]["BlockType"] for rel in b.get("Relationships") or [] for i in rel["Ids"] if i in B}
            if not kinds <= {"WORD", "SELECTION_ELEMENT"}:
                errs.append(f"CELL children {kinds}")
        if t == "LAYOUT_LIST":
            kinds = {B[i]["BlockType"] for rel in b["Relationships"] for i in rel["Ids"] if i in B}
            if kinds != {"LAYOUT_TEXT"}:
                errs.append(f"LAYOUT_LIST children {kinds}")
        elif t.startswith("LAYOUT_"):
            kinds = {B[i]["BlockType"] for rel in b.get("Relationships") or [] for i in rel["Ids"] if i in B}
            if kinds - {"LINE"}:
                errs.append(f"{t} children {kinds}")
    return errs


def table_grid(t: dict, B: dict) -> dict:
    cells = [B[i] for rel in t["Relationships"] if rel["Type"] == "CHILD" for i in rel["Ids"] if i in B]
    nr = max((c["RowIndex"] for c in cells), default=0)
    nc = max((c["ColumnIndex"] for c in cells), default=0)
    grid = [["" for _ in range(nc)] for _ in range(nr)]
    ents = [["" for _ in range(nc)] for _ in range(nr)]
    for c in cells:
        grid[c["RowIndex"] - 1][c["ColumnIndex"] - 1] = norm(text_of(c, B))
        ents[c["RowIndex"] - 1][c["ColumnIndex"] - 1] = ",".join(c.get("EntityTypes") or [])
    merged = [(B[i]["RowIndex"], B[i]["ColumnIndex"], B[i]["RowSpan"], B[i]["ColumnSpan"],
               ",".join(B[i].get("EntityTypes") or []))
              for rel in t["Relationships"] if rel["Type"] == "MERGED_CELL" for i in rel["Ids"] if i in B]
    extra = {rel["Type"]: [norm(text_of(B[i], B)) for i in rel["Ids"] if i in B]
             for rel in t["Relationships"] if rel["Type"] in ("TABLE_TITLE", "TABLE_FOOTER")}
    return {"rows": nr, "cols": nc, "grid": grid, "ents": ents, "merged": sorted(merged), "type": t.get("EntityTypes"),
            "top": round(t["Geometry"]["BoundingBox"]["Top"], 3), **extra}


def layout_items(blocks: list, B: dict) -> list:
    return [(b["BlockType"][7:], norm(text_of(b, B)), b) for b in blocks if b["BlockType"].startswith("LAYOUT_")]


def best_match(text: str, cands: list):
    best, score = None, 0.0
    for kind, t, b in cands:
        s = difflib.SequenceMatcher(None, text, t, autojunk=False).ratio() if text and t else 0.0
        if s > score:
            best, score = (kind, t, b), s
    return best, score


def agreement(simulated: dict, real_pages: list) -> tuple:
    """Compare a simulated response with real per-page block lists (real is the reference).

    Returns (counts, layout_confusion): counts holds pages_ok, words_real/words_match, lines_real/lines_match,
    layout_real/layout_match, tables_real/tables_ours/tables_shape/tables_type/tables_title/tables_footer,
    cells_real/cells_text/cells_ent, sel_real/sel_match, geo_n/geo_left/geo_top (sums of |difference|)."""
    our_pages = by_page(simulated)
    s = collections.Counter()
    conf = collections.Counter()
    s["pages_ok"] = int(len(our_pages) == len(real_pages))
    for o, r in zip(our_pages, real_pages):
        OB, RB = {b["Id"]: b for b in o}, {b["Id"]: b for b in r}
        ow_b = [b for b in o if b["BlockType"] == "WORD"]
        rw_b = [b for b in r if b["BlockType"] == "WORD"]
        sm = difflib.SequenceMatcher(None, [b["Text"] for b in ow_b], [b["Text"] for b in rw_b], autojunk=False)
        s["words_real"] += len(rw_b)
        for m in sm.get_matching_blocks():
            s["words_match"] += m.size
            for k in range(m.size):
                a, b = ow_b[m.a + k]["Geometry"]["BoundingBox"], rw_b[m.b + k]["Geometry"]["BoundingBox"]
                s["geo_n"] += 1
                s["geo_left"] += abs(a["Left"] - b["Left"])
                s["geo_top"] += abs(a["Top"] - b["Top"])
        ol = {norm(b["Text"]) for b in o if b["BlockType"] == "LINE"}
        rl = [norm(b["Text"]) for b in r if b["BlockType"] == "LINE"]
        s["lines_real"] += len(rl)
        s["lines_match"] += sum(t in ol for t in rl)
        olay = layout_items(o, OB)
        for kind, t, b in layout_items(r, RB):
            if kind == "LIST":          # judged through its items
                continue
            m, sc = best_match(t, olay) if t else (None, 0)
            got = m[0] if (m and sc >= 0.6) else ("FIGURE" if kind == "FIGURE" and any(k == "FIGURE" for k, *_ in olay) else "-")
            s["layout_real"] += 1
            s["layout_match"] += int(got == kind)
            conf[(kind, got)] += 1
        rt = sorted([table_grid(b, RB) for b in r if b["BlockType"] == "TABLE"], key=lambda x: x["top"])
        ot = sorted([table_grid(b, OB) for b in o if b["BlockType"] == "TABLE"], key=lambda x: x["top"])
        s["tables_real"] += len(rt)
        s["tables_ours"] += len(ot)
        for t in rt:
            near = min(ot, key=lambda x: abs(x["top"] - t["top"]), default=None)
            if near is None or abs(near["top"] - t["top"]) > 0.03:
                s["cells_real"] += t["rows"] * t["cols"]
                continue
            s["tables_shape"] += int((near["rows"], near["cols"]) == (t["rows"], t["cols"]))
            s["tables_type"] += int(near["type"] == t["type"])
            s["tables_title"] += int(near.get("TABLE_TITLE") == t.get("TABLE_TITLE"))
            s["tables_footer"] += int(near.get("TABLE_FOOTER") == t.get("TABLE_FOOTER"))
            for i in range(t["rows"]):
                for j in range(t["cols"]):
                    s["cells_real"] += 1
                    if i < near["rows"] and j < near["cols"]:
                        s["cells_text"] += int(near["grid"][i][j] == t["grid"][i][j])
                        s["cells_ent"] += int(near["ents"][i][j] == t["ents"][i][j])
        rs = sorted(b["SelectionStatus"] for b in r if b["BlockType"] == "SELECTION_ELEMENT")
        os_ = sorted(b["SelectionStatus"] for b in o if b["BlockType"] == "SELECTION_ELEMENT")
        s["sel_real"] += len(rs)
        s["sel_match"] += sum((collections.Counter(rs) & collections.Counter(os_)).values())
    return s, conf


def rates(s: collections.Counter) -> dict:
    """Agreement rates (0-1) and mean box errors from agreement() counts (summed over documents if you like)."""
    r = lambda a, b: (s[a] / s[b]) if s[b] else None
    return {"words": r("words_match", "words_real"), "lines": r("lines_match", "lines_real"),
            "layout": r("layout_match", "layout_real"), "table_shape": r("tables_shape", "tables_real"),
            "table_type": r("tables_type", "tables_real"), "table_title": r("tables_title", "tables_real"),
            "table_footer": r("tables_footer", "tables_real"), "cell_text": r("cells_text", "cells_real"),
            "cell_entities": r("cells_ent", "cells_real"), "selection": r("sel_match", "sel_real"),
            "mean_left_error": r("geo_left", "geo_n"), "mean_top_error": r("geo_top", "geo_n")}
