"""Textract response assembly from the page model: block order, fields, relationships, entities, pagination.

Every convention here was checked against real Amazon Textract output (see docs/real-textract-findings.md).
"""
from __future__ import annotations

import bisect
import hashlib
import re
import struct
import uuid
from typing import Callable

from .forms import fields
from .model import _CellOut, _Page, _Rec, _SelOut, _TableOut, _union


# ----------------------------------------------------------------------------------------------- blocks
class _Ids:
    def __init__(self, seed: bytes):
        self.seed, self.n = seed, 0

    def __call__(self) -> str:
        self.n += 1
        h = hashlib.sha256(self.seed + self.n.to_bytes(8, "big")).digest()
        return str(uuid.UUID(bytes=h[:16], version=4))


_F32 = struct.Struct("<f")


def _f32(v: float) -> float:
    """Real Textract coordinates are float32 values (127,980 of 127,980 in the real responses)."""
    return _F32.unpack(_F32.pack(v))[0]


def _geom(x, y, w, h, pw, ph, word: bool = False) -> dict:
    l = min(max(x / pw, 0.0), 1.0)
    t = min(max(y / ph, 0.0), 1.0)
    r = min(max((x + w) / pw, l), 1.0)
    b = min(max((y + h) / ph, t), 1.0)
    W, H, L, T, R, B = (_f32(v) for v in (r - l, b - t, l, t, r, b))
    g = {"BoundingBox": {"Width": W, "Height": H, "Left": L, "Top": T},
         "Polygon": [{"X": L, "Y": T}, {"X": R, "Y": T}, {"X": R, "Y": B}, {"X": L, "Y": B}]}
    if word:
        # real WORD blocks carry RotationAngle 0.0 in their Geometry (7,568 of 7,568, sync and async); no other
        # block type has it
        g["RotationAngle"] = 0.0
    return g


def _cluster(values, tol=3.0) -> list:
    out: list = []
    for v in sorted(values):
        if out and v - out[-1] < tol:
            continue
        out.append(v)
    return out


def _nearest(bounds, v) -> int:
    i = bisect.bisect_left(bounds, v)
    if i == 0:
        return 0
    if i >= len(bounds):
        return len(bounds) - 1
    return i if bounds[i] - v < v - bounds[i - 1] else i - 1


def _row_order(lines: list) -> list:
    """LINE (and so WORD) order of real Textract output: top to bottom by visual row, left to right in a row, across
    the whole page; two text columns interleave line by line (layout blocks keep column reading order)."""
    boxes = [(l.box(), l) for l in lines]
    boxes.sort(key=lambda b: (b[0][1], b[0][0]))
    rows: list = []
    for box, l in boxes:
        if rows and box[1] < rows[-1][0] + 0.75 * rows[-1][1]:
            rows[-1][2].append((box, l))
        else:
            rows.append([box[1], max(box[3], 1.0), [(box, l)]])
    return [l for _, _, row in rows for _, l in sorted(row, key=lambda b: b[0][0])]


def _is_summary(text: str) -> bool:
    """The first cell of a table's last row names a total."""
    return bool(re.match(r"(?i)^\s*(sub\s*(?:-\s*)?total|grand total|total|sum)\b", text))


def _cell_text(c: _CellOut) -> str:
    return " ".join(w.text for w in c.words)


def _table_blocks(to: _TableOut, page: _Page, ids: _Ids, conf: float, G: Callable, fin: Callable):
    xs = _cluster([c.x for c in to.cells] + [c.x + c.w for c in to.cells])
    ys = to.row_ys
    ncols, nrows = max(len(xs) - 1, 1), max(len(ys) - 1, 1)
    if len(xs) < 2:
        xs = [xs[0] if xs else 0.0, (xs[0] if xs else 0.0) + 1.0]
    unit = [[None] * ncols for _ in range(nrows)]
    regions = []
    for c in to.cells:
        c0, c1 = _nearest(xs, c.x), _nearest(xs, c.x + c.w)
        c1 = min(max(c1, c0 + 1), ncols)
        r0, r1 = c.row, min(c.row + c.rows, nrows)
        for r in range(r0, r1):
            for k in range(c0, c1):
                if unit[r][k] is None:
                    unit[r][k] = c
        regions.append((c, r0, r1, c0, c1))
    cell_ids = [[ids() for _ in range(ncols)] for _ in range(nrows)]
    kids: dict = {}
    sels: list = []
    for c, r0, r1, c0, c1 in regions:
        for item in list(c.words) + list(c.sels):
            if isinstance(item, _SelOut):
                item.id = ids()
                sels.append(item)
            cx, cy = item.x + item.w / 2, item.y + item.h / 2
            r = min(max(bisect.bisect_right(ys, cy) - 1, r0), r1 - 1)
            k = min(max(bisect.bisect_right(xs, cx) - 1, c0), c1 - 1)
            kids.setdefault((r, k), []).append(item.id)
    # entity types
    info = to.info
    ent: dict = {}
    region_ent: dict = {}
    def full_row(r):    # the row is one region across all columns (an embedded title, footer or section title)
        rs = [rg for rg in regions if rg[1] == r]
        return len(rs) == 1 and ncols > 1 and rs[0][3] == 0 and rs[0][4] == ncols and bool(rs[0][0].words)

    title_row = to.first and nrows > 1 and full_row(0) and not any(c.header for c in to.cells if c.row == 0)
    # a 2-column label/value grid ("Name:" | "Jane") has no column headers
    lefts = [_cell_text(c) for c, r0, r1, c0, c1 in regions if c0 == 0 and c.words]
    kv_grid = ncols == 2 and lefts and sum(t.rstrip().endswith(":") for t in lefts) >= 0.6 * len(lefts)
    head_rows = {c.row for c in to.cells if c.header}
    if not head_rows and to.first and nrows > 1 and not kv_grid:
        # the first row, or the row under an embedded title row (Textract's example: title row 1, headers row 2)
        hr = 1 if title_row else 0
        row = [c for c in to.cells if c.row == hr]
        texts = [c for c in row if c.words]
        if hr < nrows - 1 and ((info.first_row_styled and hr == 0) or (texts and all(c.bold for c in texts))
                               or (row and all(c.shaded for c in row) and not all(c.shaded for c in to.cells))):
            head_rows = {hr}
    to.head_rows = set(head_rows)       # read by core.forms: a header row is not a label/value row
    if to.first:
        info.has_header = bool(head_rows)
    last_row = sorted((rg for rg in regions if rg[1] == nrows - 1 and rg[0].words), key=lambda rg: rg[3])
    summary = bool(to.last and nrows > 1 and last_row and _is_summary(_cell_text(last_row[0][0])))
    embedded: dict = {}
    for c, r0, r1, c0, c1 in regions:
        full = ncols > 1 and c0 == 0 and c1 == ncols and bool(c.words)
        label = None
        if full and r0 == 0 and title_row:
            label = "TABLE_TITLE"
            embedded["TABLE_TITLE"] = c
        elif r0 in head_rows:
            label = "COLUMN_HEADER"
        # full-width rows inside or at the end of a table carry no entity in real output (0/3), so no
        # TABLE_SECTION_TITLE or TABLE_FOOTER cells here
        elif summary and r0 == nrows - 1:
            label = "TABLE_SUMMARY"
        if label:
            region_ent[id(c)] = label
            for r in range(r0, r1):
                for k in range(c0, c1):
                    ent[(r, k)] = label
    all_cells: list = []
    for r in range(nrows):
        for k in range(ncols):
            b = {"BlockType": "CELL", "Confidence": conf, "RowIndex": r + 1, "ColumnIndex": k + 1, "RowSpan": 1,
                 "ColumnSpan": 1, "Geometry": G(xs[k], ys[r], xs[k + 1] - xs[k], ys[r + 1] - ys[r]),
                 "Id": cell_ids[r][k]}
            if kids.get((r, k)):
                b["Relationships"] = [{"Type": "CHILD", "Ids": kids[(r, k)]}]
            if (r, k) in ent:
                b["EntityTypes"] = [ent[(r, k)]]
            all_cells.append(fin(b))
    merged = []
    for c, r0, r1, c0, c1 in regions:
        if r1 - r0 > 1 or c1 - c0 > 1:
            b = {"BlockType": "MERGED_CELL", "Confidence": conf, "RowIndex": r0 + 1, "ColumnIndex": c0 + 1,
                 "RowSpan": r1 - r0, "ColumnSpan": c1 - c0,
                 "Geometry": G(xs[c0], ys[r0], xs[c1] - xs[c0], ys[r1] - ys[r0]), "Id": ids(),
                 "Relationships": [{"Type": "CHILD", "Ids": [cell_ids[r][k] for r in range(r0, r1)
                                                              for k in range(c0, c1)]}]}
            if id(c) in region_ent:
                b["EntityTypes"] = [region_ent[id(c)]]
            merged.append(fin(b))
    rels = [{"Type": "CHILD", "Ids": [b["Id"] for b in all_cells]}]
    if merged:
        rels.append({"Type": "MERGED_CELL", "Ids": [b["Id"] for b in merged]})
    extra = []
    # a title is looked up on the fragment's own page: the first page's title, or (PDF: real output on these files) the
    # page header just above a table that continues at the top of a page
    for kind, placed, flag in (("TABLE_TITLE", info.title_placed, True), ("TABLE_FOOTER", info.footer_placed, to.last)):
        words = []
        if kind == "TABLE_TITLE" and kind in embedded:
            # an embedded title row wins over a heading above (meeting minutes: "Action items" row, not "4. Action Items")
            placed = None
        if placed is not None and flag:
            words = [w for pg, outs in placed if pg is page for l in outs for w in l.words]
        if not words and kind in embedded:
            # an embedded title/footer row also gets a TABLE_TITLE/TABLE_FOOTER block over the same WORD ids
            # (real responses: the TABLE_TITLE block holds the same WORD ids as the title cells)
            words = list(embedded[kind].words)
        if not words:
            continue
        b = fin({"BlockType": kind, "Confidence": conf, "Geometry": G(*_union(w.ink() for w in words)),
                 "Id": ids(), "Relationships": [{"Type": "CHILD", "Ids": [w.id for w in words]}]})
        extra.append(b)
        rels.append({"Type": kind, "Ids": [b["Id"]]})
    table = fin({"BlockType": "TABLE", "Confidence": conf,
                 "Geometry": G(xs[0], ys[0], xs[-1] - xs[0], ys[-1] - ys[0]), "Id": ids(), "Relationships": rels,
                 # STRUCTURED_TABLE "Identifies a table with column headers where the content of each row corresponds
                 # to the headers" (API reference); in the real responses it holds for 15 of 18 tables. Continuation
                 # pages keep the type of the table's first page.
                 "EntityTypes": ["STRUCTURED_TABLE" if (head_rows or info.has_header) else "SEMI_STRUCTURED_TABLE"]})
    sel_blocks = [fin({"BlockType": "SELECTION_ELEMENT", "Confidence": conf, "Geometry": G(s.x, s.y, s.w, s.h),
                       "Id": s.id, "SelectionStatus": "SELECTED" if s.selected else "NOT_SELECTED"}) for s in sels]
    return [table] + all_cells + merged, extra, sel_blocks


def _layout_blocks(recs: list, ids: _Ids, conf: float, G: Callable, fin: Callable) -> list:
    joined: list = []
    for rec in recs:
        # consecutive regions of one group (e.g. stacked "Label: value" lines) are one block in real output
        if joined and rec.group is not None and joined[-1].group == rec.group and joined[-1].kind == rec.kind:
            joined[-1] = _Rec(rec.kind, joined[-1].lines + rec.lines, None, rec.group)
        else:
            joined.append(rec)
    recs = joined
    out, i = [], 0
    while i < len(recs):
        rec = recs[i]
        if rec.kind == "LIST_ITEM":
            group = []
            while i < len(recs) and recs[i].kind == "LIST_ITEM":
                group.append(recs[i])
                i += 1
            items = [fin({"BlockType": "LAYOUT_TEXT", "Confidence": conf, "Geometry": G(*g.ink()), "Id": ids(),
                          "Relationships": [{"Type": "CHILD", "Ids": [l.id for l in g.lines]}]}) for g in group]
            out.append(fin({"BlockType": "LAYOUT_LIST", "Confidence": conf,
                            "Geometry": G(*_union(g.ink() for g in group)), "Id": ids(),
                            "Relationships": [{"Type": "CHILD", "Ids": [b["Id"] for b in items]}]}))
            out.extend(items)
            continue
        if rec.kind == "KEY_VALUE":
            # adjacent key/value lines form one key/value region (textract-response-parser: "Probably multiple"
            # fields per LayoutKeyValue)
            group = []
            while i < len(recs) and recs[i].kind == "KEY_VALUE":
                group.append(recs[i])
                i += 1
            lines = [l for g in group for l in g.lines]
            out.append(fin({"BlockType": "LAYOUT_KEY_VALUE", "Confidence": conf,
                            "Geometry": G(*_union(g.ink() for g in group)), "Id": ids(),
                            "Relationships": [{"Type": "CHILD", "Ids": [l.id for l in lines]}]}))
            continue
        b = {"BlockType": "LAYOUT_" + rec.kind, "Confidence": conf, "Geometry": G(*rec.ink()), "Id": ids()}
        if rec.lines:
            b["Relationships"] = [{"Type": "CHILD", "Ids": [l.id for l in rec.lines]}]
        out.append(fin(b))
        i += 1
    return out


def _form_blocks(pg: _Page, ids: _Ids, conf: float, G: Callable, fin: Callable) -> list:
    """KEY_VALUE_SET blocks as real output writes them: each KEY followed by its VALUE; the KEY's Relationships are
    VALUE then CHILD; a VALUE with nothing in it has no Relationships (45 of 426); KEY and VALUE boxes are the union
    of their words (within 0.5 pt); both are children of the PAGE."""
    out = []
    for f in fields(pg):
        key = [w for w in f.key if w.id]
        if not key:
            continue
        kids = [w.id for w in f.value if w.id] + [s.id for s in f.sels if s.id]
        if f.value or f.sels:
            box = _union([w.ink() for w in f.value if w.id] + [(s.x, s.y, s.w, s.h) for s in f.sels if s.id])
        else:
            box = f.blank or _union(w.ink() for w in key)
        vid = ids()
        out.append(fin({"BlockType": "KEY_VALUE_SET", "Confidence": conf, "Geometry": G(*_union(w.ink() for w in key)),
                        "Id": ids(), "Relationships": [{"Type": "VALUE", "Ids": [vid]},
                                                       {"Type": "CHILD", "Ids": [s.id for s in f.key_sels if s.id]
                                                        + [w.id for w in key]}],
                        "EntityTypes": ["KEY"]}))
        value = {"BlockType": "KEY_VALUE_SET", "Confidence": conf, "Geometry": G(*box), "Id": vid}
        if kids:
            value["Relationships"] = [{"Type": "CHILD", "Ids": kids}]
        value["EntityTypes"] = ["VALUE"]
        out.append(fin(value))
    return out


def paginate(response: dict, max_results: int = 1000) -> list:
    """Split a response into the pages GetDocumentAnalysis returns: at most max_results blocks each, NextToken on
    every page but the last (MaxResults: "The default value is 1,000")."""
    blocks = response["Blocks"]
    chunks = [blocks[i:i + max_results] for i in range(0, len(blocks), max_results)] or [[]]
    out = []
    for n, chunk in enumerate(chunks):
        page = {k: v for k, v in response.items() if k != "Blocks"}
        page["Blocks"] = chunk
        if n + 1 < len(chunks):
            page["NextToken"] = hashlib.sha256(f"{response['ResponseMetadata']['RequestId']}:{n}".encode()).hexdigest()
        out.append({k: page[k] for k in ("DocumentMetadata", "JobStatus", "NextToken", "Blocks",
                                         "AnalyzeDocumentModelVersion", "DetectDocumentTextModelVersion",
                                         "ResponseMetadata") if k in page})
    return out


def _emit(pages: list, feats: set, mode: str, conf: float, seed: bytes) -> dict:
    ids = _Ids(seed)
    # real sync AnalyzeDocument responses carry no "Page" field (27 of 27 calls); async ones have it on every block
    with_page = mode == "async"
    blocks: list = []
    for pg in pages:
        pnum = pg.idx + 1
        G = lambda x, y, w, h, word=False, _pw=pg.pw, _ph=pg.ph: _geom(x, y, w, h, _pw, _ph, word)

        def fin(b, _p=pnum):
            if with_page:
                b["Page"] = _p
            return b

        lines = _row_order([l for z in ("head", "body", "foot") for l in pg.lines[z] if l.words])
        page_block = {"BlockType": "PAGE", "Geometry": G(0, 0, pg.pw, pg.ph), "Id": ids(),
                      "Relationships": [{"Type": "CHILD", "Ids": []}]}
        for l in lines:
            l.id = ids()
            for w in l.words:
                w.id = ids()
        out = [page_block]
        out += [fin({"BlockType": "LINE", "Confidence": conf, "Text": " ".join(w.text for w in l.words),
                     "Geometry": G(*l.ink()), "Id": l.id,
                     "Relationships": [{"Type": "CHILD", "Ids": [w.id for w in l.words]}]}) for l in lines]
        out += [fin({"BlockType": "WORD", "Confidence": conf, "Text": w.text, "TextType": "PRINTED",
                     "Geometry": G(*w.ink(), word=True), "Id": w.id}) for l in lines for w in l.words]
        children = [l.id for l in lines]
        if "TABLES" in feats:
            sel_all, tab_all, extra_all = [], [], []
            for to in sorted(pg.tables, key=lambda t: (round(t.row_ys[0], 1), min(c.x for c in t.cells) if t.cells else 0)):
                if not to.cells:
                    continue
                tb, extra, sels = _table_blocks(to, pg, ids, conf, G, fin)
                tab_all += tb
                extra_all += extra
                sel_all += sels
                children.append(tb[0]["Id"])
        else:
            sel_all, tab_all, extra_all = [], [], []
        if "FORMS" in feats:
            if "TABLES" not in feats:
                # the checkboxes in cells are returned by FORMS too; the tables themselves are not
                for to in pg.tables:
                    if to.cells:
                        sel_all += _table_blocks(to, pg, ids, conf, G, fin)[2]
            # FORMS adds the checkboxes outside tables (10 of 10 real pages that have them; TABLES alone returns only
            # those in cells)
            for s in pg.sels:
                s.id = ids()
            sel_all = sel_all + [fin({"BlockType": "SELECTION_ELEMENT", "Confidence": conf,
                                      "Geometry": G(s.x, s.y, s.w, s.h), "Id": s.id,
                                      "SelectionStatus": "SELECTED" if s.selected else "NOT_SELECTED"}) for s in pg.sels]
        out += sel_all + tab_all + extra_all
        if "FORMS" in feats:
            kv = _form_blocks(pg, ids, conf, G, fin)
            out += kv
            children += [b["Id"] for b in kv]
        if "SIGNATURES" in feats:
            signed = [fin({"BlockType": "SIGNATURE", "Confidence": conf, "Geometry": G(*b), "Id": ids()}) for b in pg.signatures]
            out += signed
            children += [b["Id"] for b in signed]
        if "LAYOUT" in feats:
            recs = [r for z in ("head", "body", "foot") for r in pg.recs[z] if r.lines or r.kind == "FIGURE"]
            for r in recs:
                r.lines = [l for l in r.lines if l.words and l.id]
            lay = _layout_blocks([r for r in recs if r.lines or r.kind == "FIGURE"], ids, conf, G, fin)
            out += lay
            children += [b["Id"] for b in lay]
        page_block["Relationships"][0]["Ids"] = children
        if not children:
            del page_block["Relationships"]     # Textract omits Relationships on blocks without children
        fin(page_block)
        blocks += out
    resp: dict = {"DocumentMetadata": {"Pages": len(pages)}}
    if mode == "async":
        resp["JobStatus"] = "SUCCEEDED"
    resp["Blocks"] = blocks
    resp["AnalyzeDocumentModelVersion" if feats else "DetectDocumentTextModelVersion"] = "1.0"
    rid = ids()
    resp["ResponseMetadata"] = {"RequestId": rid, "HTTPStatusCode": 200,
                                "HTTPHeaders": {"x-amzn-requestid": rid, "content-type": "application/x-amz-json-1.1"},
                                "RetryAttempts": 0}
    return resp


build_response = _emit   # public name: (pages, feats, mode, confidence, seed) -> Textract-shaped response dict
