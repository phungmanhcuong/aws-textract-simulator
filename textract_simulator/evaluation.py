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
    """{BlockType: {field-name sequence without "Page"}, "Geometry:" + BlockType: {Geometry field sequence}} seen in
    (real) responses."""
    seen = collections.defaultdict(set)
    for r in responses:
        for b in r["Blocks"]:
            seen[b["BlockType"]].add(tuple(k for k in b if k != "Page"))
            seen["Geometry:" + b["BlockType"]].add(tuple(b["Geometry"]))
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
            gkeys, gtype = tuple(b["Geometry"]), "Geometry:" + b["BlockType"]
            if gtype in field_orders and gkeys not in field_orders[gtype]:
                errs.append(f"{b['BlockType']} Geometry fields {gkeys}")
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
            # with FORMS the KEY_VALUE_SET blocks are PAGE children too (852 of 852 in the real responses)
            bad = {k for k in kinds if k not in ("LINE", "TABLE", "KEY_VALUE_SET") and not k.startswith("LAYOUT_")}
            if bad:
                errs.append(f"PAGE children {bad}")
        if t == "KEY_VALUE_SET":
            ent = b.get("EntityTypes")
            rels = {r["Type"]: r["Ids"] for r in b.get("Relationships") or []}
            if ent == ["KEY"]:
                vals = [B[i] for i in rels.get("VALUE", []) if i in B]
                if len(vals) != 1 or vals[0].get("EntityTypes") != ["VALUE"] or not rels.get("CHILD"):
                    errs.append("KEY without exactly one VALUE and its own words")
            elif ent != ["VALUE"]:
                errs.append(f"KEY_VALUE_SET EntityTypes {ent}")
            if any(B[i]["BlockType"] not in ("WORD", "SELECTION_ELEMENT") for i in rels.get("CHILD", []) if i in B):
                errs.append("KEY_VALUE_SET child that is not a WORD or SELECTION_ELEMENT")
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
    boxes = {(c["RowIndex"] - 1, c["ColumnIndex"] - 1): c["Geometry"]["BoundingBox"] for c in cells}
    return {"rows": nr, "cols": nc, "grid": grid, "ents": ents, "merged": sorted(merged), "type": t.get("EntityTypes"),
            "top": round(t["Geometry"]["BoundingBox"]["Top"], 3), "boxes": boxes, **extra}


def layout_items(blocks: list, B: dict) -> list:
    return [(b["BlockType"][7:], norm(text_of(b, B)), b) for b in blocks if b["BlockType"].startswith("LAYOUT_")]


def best_match(text: str, cands: list, prefer: Optional[str] = None):
    """The candidate (kind, text, block) whose text is most like `text`; on a tie the one of kind `prefer` (a list
    of one item has the same text as its item)."""
    best, score = None, 0.0
    for kind, t, b in cands:
        s = difflib.SequenceMatcher(None, text, t, autojunk=False).ratio() if text and t else 0.0
        if s > score or (best is not None and s == score and prefer and kind == prefer and best[0] != prefer):
            best, score = (kind, t, b), s
    return best, score


BOX_KINDS = ("word", "line", "cell", "layout", "checkbox")


def _box_pair(s: collections.Counter, kind: str, a: dict, b: dict):
    """Add how far a simulated BoundingBox (a) is from its real counterpart (b): |difference| of each field, and
    whether the intersection over union reaches 0.5 and 0.75."""
    ix = min(a["Left"] + a["Width"], b["Left"] + b["Width"]) - max(a["Left"], b["Left"])
    iy = min(a["Top"] + a["Height"], b["Top"] + b["Height"]) - max(a["Top"], b["Top"])
    inter = max(ix, 0.0) * max(iy, 0.0)
    union = a["Width"] * a["Height"] + b["Width"] * b["Height"] - inter
    iou = inter / union if union > 0 else 0.0
    s[kind + "_n"] += 1
    s[kind + "_iou50"] += iou >= 0.5
    s[kind + "_iou75"] += iou >= 0.75
    for k in ("Left", "Top", "Width", "Height"):
        s[f"{kind}_d{k}"] += abs(a[k] - b[k])


def agreement(simulated: dict, real_pages: list) -> tuple:
    """Compare a simulated response with real per-page block lists (real is the reference).

    Returns (counts, layout_confusion): counts holds pages_ok, words_real/words_match, lines_real/lines_match,
    layout_real/layout_match, tables_real/tables_ours/tables_shape/tables_type/tables_title/tables_footer,
    cells_real/cells_text/cells_ent, sel_real/sel_match, and for the boxes of matched blocks of each kind in
    BOX_KINDS: <kind>_n, <kind>_iou50, <kind>_iou75 and <kind>_dLeft/_dTop/_dWidth/_dHeight (sums of |difference|).
    Matching: WORDs by text alignment, LINEs by identical text, CELLs by position in a table of the same shape, layout
    blocks by text and class, SELECTION_ELEMENTs in reading order."""
    our_pages = by_page(simulated)
    s = collections.Counter()
    conf = collections.Counter()
    s["pages_ok"] = int(len(our_pages) == len(real_pages))
    box = lambda b: b["Geometry"]["BoundingBox"]
    for o, r in zip(our_pages, real_pages):
        OB, RB = {b["Id"]: b for b in o}, {b["Id"]: b for b in r}
        ow_b = [b for b in o if b["BlockType"] == "WORD"]
        rw_b = [b for b in r if b["BlockType"] == "WORD"]
        sm = difflib.SequenceMatcher(None, [b["Text"] for b in ow_b], [b["Text"] for b in rw_b], autojunk=False)
        s["words_real"] += len(rw_b)
        for m in sm.get_matching_blocks():
            s["words_match"] += m.size
            for k in range(m.size):
                _box_pair(s, "word", box(ow_b[m.a + k]), box(rw_b[m.b + k]))
        ol = collections.defaultdict(list)
        for b in o:
            if b["BlockType"] == "LINE":
                ol[norm(b["Text"])].append(b)
        rl = [b for b in r if b["BlockType"] == "LINE"]
        s["lines_real"] += len(rl)
        s["lines_match"] += sum(norm(b["Text"]) in ol for b in rl)
        for b in rl:
            if ol.get(norm(b["Text"])):
                _box_pair(s, "line", box(ol[norm(b["Text"])].pop(0)), box(b))
        olay = layout_items(o, OB)
        for kind, t, b in layout_items(r, RB):
            if kind == "LIST":          # judged through its items
                continue
            m, sc = best_match(t, olay, prefer=kind) if t else (None, 0)
            figure = kind == "FIGURE" and any(k == "FIGURE" for k, *_ in olay)
            got = m[0] if (m and sc >= 0.6) else ("FIGURE" if figure else "-")
            s["layout_real"] += 1
            s["layout_match"] += int(got == kind)
            conf[(kind, got)] += 1
            if m and sc >= 0.6 and got == kind:
                _box_pair(s, "layout", box(m[2]), box(b))
        rt = sorted([table_grid(b, RB) for b in r if b["BlockType"] == "TABLE"], key=lambda x: x["top"])
        ot = sorted([table_grid(b, OB) for b in o if b["BlockType"] == "TABLE"], key=lambda x: x["top"])
        s["tables_real"] += len(rt)
        s["tables_ours"] += len(ot)
        for t in rt:
            near = min(ot, key=lambda x: abs(x["top"] - t["top"]), default=None)
            if near is None or abs(near["top"] - t["top"]) > 0.03:
                s["cells_real"] += t["rows"] * t["cols"]
                continue
            same_shape = (near["rows"], near["cols"]) == (t["rows"], t["cols"])
            s["tables_shape"] += int(same_shape)
            s["tables_type"] += int(near["type"] == t["type"])
            s["tables_title"] += int(near.get("TABLE_TITLE") == t.get("TABLE_TITLE"))
            s["tables_footer"] += int(near.get("TABLE_FOOTER") == t.get("TABLE_FOOTER"))
            for i in range(t["rows"]):
                for j in range(t["cols"]):
                    s["cells_real"] += 1
                    if i < near["rows"] and j < near["cols"]:
                        s["cells_text"] += int(near["grid"][i][j] == t["grid"][i][j])
                        s["cells_ent"] += int(near["ents"][i][j] == t["ents"][i][j])
                    if same_shape and (i, j) in near["boxes"] and (i, j) in t["boxes"]:
                        _box_pair(s, "cell", near["boxes"][(i, j)], t["boxes"][(i, j)])
        reading = lambda b: (round(box(b)["Top"], 2), box(b)["Left"])
        rsel = sorted((b for b in r if b["BlockType"] == "SELECTION_ELEMENT"), key=reading)
        osel = sorted((b for b in o if b["BlockType"] == "SELECTION_ELEMENT"), key=reading)
        rs = sorted(b["SelectionStatus"] for b in rsel)
        os_ = sorted(b["SelectionStatus"] for b in osel)
        s["sel_real"] += len(rs)
        s["sel_match"] += sum((collections.Counter(rs) & collections.Counter(os_)).values())
        if len(rsel) == len(osel):
            for a, b in zip(osel, rsel):
                _box_pair(s, "checkbox", box(a), box(b))
    return s, conf


def rates(s: collections.Counter) -> dict:
    """Agreement rates (0-1) and mean box errors from agreement() counts (summed over documents if you like).
    mean_*_error: WORD boxes, page fractions; <kind>_box_iou50/75: share of matched boxes of that kind whose
    intersection over union with the real box is at least 0.5/0.75."""
    r = lambda a, b: (s[a] / s[b]) if s[b] else None
    out = {"words": r("words_match", "words_real"), "lines": r("lines_match", "lines_real"),
           "layout": r("layout_match", "layout_real"), "table_shape": r("tables_shape", "tables_real"),
           "table_type": r("tables_type", "tables_real"), "table_title": r("tables_title", "tables_real"),
           "table_footer": r("tables_footer", "tables_real"), "cell_text": r("cells_text", "cells_real"),
           "cell_entities": r("cells_ent", "cells_real"), "selection": r("sel_match", "sel_real")}
    for k in ("Left", "Top", "Width", "Height"):
        out[f"mean_{k.lower()}_error"] = r("word_d" + k, "word_n")
    for kind in BOX_KINDS:
        out[kind + "_box_iou50"] = r(kind + "_iou50", kind + "_n")
        out[kind + "_box_iou75"] = r(kind + "_iou75", kind + "_n")
    return out


def without_forms(resp: dict) -> dict:
    """A FORMS + TABLES + LAYOUT response as the same call without FORMS returns it: no KEY_VALUE_SET blocks and no
    SELECTION_ELEMENT outside table cells. On 39 of 39 real pages requested both ways nothing else differs."""
    in_cell = {i for b in resp["Blocks"] if b["BlockType"] in ("CELL", "MERGED_CELL")
               for rel in b.get("Relationships") or [] for i in rel["Ids"]}
    drop = {b["Id"] for b in resp["Blocks"] if b["BlockType"] == "KEY_VALUE_SET"
            or (b["BlockType"] == "SELECTION_ELEMENT" and b["Id"] not in in_cell)}
    if not drop:
        return resp
    blocks = []
    for b in resp["Blocks"]:
        if b["Id"] in drop:
            continue
        if b["BlockType"] == "PAGE" and b.get("Relationships"):
            b = dict(b, Relationships=[dict(r, Ids=[i for i in r["Ids"] if i not in drop]) for r in b["Relationships"]])
        blocks.append(b)
    return dict(resp, Blocks=blocks)


def form_pairs(blocks: list) -> list:
    """(key text, value text) of every KEY_VALUE_SET pair of one page; a checkbox value reads "[X]" or "[ ]"."""
    B = {b["Id"]: b for b in blocks}

    def text(b: dict) -> str:
        parts = []
        for rel in b.get("Relationships") or []:
            if rel["Type"] == "CHILD":
                for i in rel["Ids"]:
                    c = B.get(i)
                    if c is None:
                        continue
                    if c["BlockType"] == "SELECTION_ELEMENT":
                        parts.append("[X]" if c.get("SelectionStatus") == "SELECTED" else "[ ]")
                    else:
                        parts.append(c.get("Text") or "")
        return norm(" ".join(parts))

    out = []
    for b in blocks:
        if b["BlockType"] == "KEY_VALUE_SET" and "KEY" in (b.get("EntityTypes") or []):
            vids = [i for rel in b.get("Relationships") or [] if rel["Type"] == "VALUE" for i in rel["Ids"]]
            value = " ".join(text(B[i]) for i in vids if i in B)
            if value and set(value.split()) <= {"[X]", "[ ]"}:
                value = " ".join(sorted(value.split()))      # the order of several boxes in a value is not fixed
            out.append((text(b), value))
    return out


def forms_agreement(simulated: dict, real_pages: list) -> collections.Counter:
    """Counts for FORMS: real pairs, simulated pairs, pairs whose key text is equal (each real pair matched once),
    and of those the ones whose value is equal too."""
    s = collections.Counter()
    sim_pages = by_page(simulated)
    for i, real in enumerate(real_pages):
        rp = form_pairs(real)
        sp = form_pairs(sim_pages[i]) if i < len(sim_pages) else []
        s["keys_real"] += len(rp)
        s["keys_sim"] += len(sp)
        pool = collections.defaultdict(list)
        for k, v in sp:
            pool[k.lower()].append(v)
        for k, v in rp:
            cands = pool.get(k.lower())
            if cands:
                s["keys_match"] += 1
                if v in cands:
                    cands.remove(v)
                    s["values_match"] += 1
                else:
                    cands.pop(0)
    return s
