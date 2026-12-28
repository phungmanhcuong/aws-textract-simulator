"""Lay PDF pages out into the page model that core.emit turns into Textract blocks.

The text and its positions come from the PDF; this module decides how Textract groups them: header and footer zones,
LINEs, tables (from rulings, or from column-aligned rows), paragraphs and their layout classes, figures and checkboxes.
"""
from __future__ import annotations

import collections
import re
import statistics
from dataclasses import dataclass, field
from typing import Optional

from ...core.fonts import _checkbox, _Font, _ink
from ...core.model import TableInfo, _CellOut, _LineOut, _Page, _Rec, _SelOut, _TableOut, _WordOut
from ...core.ocr import reading_kind
from . import rules
from .reader import BULLETS, WEAK_BULLETS, PdfPage, PdfWord

GAP = 1.8           # a gap wider than this many font sizes starts a new LINE (as in the .docx layout)
SNAP = 2.5          # rulings closer than this (pt) are one line
JOIN = 4.0          # collinear ruling pieces this close join up, and a line ending this close to another touches it
                    # (Word draws some cell borders as pieces with 2.9 pt gaps that start 2.7 pt off the row line)
PAGE_NO = re.compile(r"^\s*(page\s+)?\d{1,4}(\s*(of|/)\s*\d{1,4})?\s*$|^\s*-\s*\d{1,4}\s*-\s*$", re.I)
NUM_LABEL = re.compile(r"^(\(?\d{1,3}[.)]|\d{1,3}(\.\d{1,3})+\.?|\(?[a-zA-Z][.)]|\([ivxlcdm]{1,6}\)|[ivxlcdm]{1,6}\.|"
                       r"\([IVXLCDM]{1,6}\)|[IVXLCDM]{1,6}\.)$")
CAPTION = re.compile(r"^(table|figure|exhibit|chart)\s+\d+", re.I)
NOTE = re.compile(r"^(sources?|notes?)\s*:", re.I)
BLANK = re.compile(r"_{3,}")       # a fill-in blank ("____" in a sign-off table is 4 long)
LABEL = re.compile(r"^\s*([^:\n]{1,40}?)\s*:")
PARTY = re.compile(r"\b(inc|corp|corporation|llc|l\.l\.c|ltd|limited|plc|gmbh|co|company|lp|llp)\b\.?"
                   r"|\([^)]+\)\s*$", re.I)
LEADER_CHARS = ".\u00b7\u2026"    # a dot leader is four or more of these, alone or glued to the word before it
CONTACT = re.compile(r"\S@\S|\b(tel|phone|fax|e-?mail|www)\b|\b(?-i:[A-Z]{2})\s+\d{5}(-\d{4})?\b"
                     r"|\(?\+?\d{1,3}\)?[\s.-]?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}"
                     r"|\b\d{1,6}\s+\w.*\b(street|st|avenue|ave|boulevard|blvd|road|rd|parkway|pkwy|drive|dr|lane|way|"
                     r"suite|plaza|square)\b", re.I)


@dataclass
class _Sect:
    page_w: float
    page_h: float


@dataclass
class _Seg:
    """Words of one visual row that Textract reads as one LINE (no wide gap and no "|" between them)."""
    words: list                                     # PdfWord, left to right
    marks: list = field(default_factory=list)       # (x0, top, x1, bottom) of bullets and "____" runs
    bullet: bool = False
    leader: float = 0.0                             # the LINE follows a dot leader on its row: where the leader ends
    out: Optional[_LineOut] = None

    @property
    def x0(self):
        return min([w.x0 for w in self.words] + [m[0] for m in self.marks])

    @property
    def x1(self):
        return max([w.x1 for w in self.words] + [m[2] for m in self.marks])

    @property
    def top(self):
        return min(w.top for w in self.words)

    @property
    def bottom(self):
        return max(w.bottom for w in self.words)

    @property
    def base(self):
        return max(w.base for w in self.words)

    @property
    def size(self):
        return max(w.size for w in self.words)

    @property
    def bold(self):
        n = sum(len(w.text) for w in self.words)
        return n > 0 and sum(len(w.text) for w in self.words if w.bold) * 2 > n

    @property
    def text(self):
        return " ".join(w.text for w in self.words)


@dataclass
class _Unit:
    """LINEs that a paragraph takes together: one LINE, or a label and its value in a borderless table row."""
    segs: list
    key: Optional[tuple] = None     # (table, column pair) in a borderless table
    row: int = 0

    @property
    def x0(self):
        return min(s.x0 for s in self.segs)

    @property
    def base(self):
        return max(s.base for s in self.segs)

    @property
    def size(self):
        return max(s.size for s in self.segs)


@dataclass
class _Grid:
    xs: list
    ys: list
    regions: list           # (r0, r1, c0, c1)
    page: int

    @property
    def box(self):
        return self.xs[0], self.ys[0], self.xs[-1], self.ys[-1]


# ----------------------------------------------------------------------------------------------- rows and LINEs
def _rows(words: list) -> list:
    """Words grouped into visual rows by baseline, left to right."""
    rows: list = []
    for w in sorted(words, key=lambda w: (w.base, w.x0)):
        for row in rows:
            ref = row[0]
            if abs(w.base - ref.base) <= 0.35 * max(w.size, ref.size) and w.top < ref.bottom and ref.top < w.bottom:
                row.append(w)
                break
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w.x0) for r in sorted(rows, key=lambda r: min(w.base for w in r))]


def _leader_start(text: str) -> Optional[int]:
    """Where the dot leader that ends `text` starts (a line break may follow it), or None."""
    end = len(text.removesuffix("\n"))
    start = len(text[:end].rstrip(LEADER_CHARS))
    return start if end - start >= 4 else None


def _segments(row: list) -> list:
    """A visual row cut into LINEs: a gap wider than 1.8 font sizes or a lone "|" starts a new LINE; bullets and
    "____" runs are not WORDs (marks of the LINE they lead or follow)."""
    segs: list = []
    cur: Optional[_Seg] = None
    pending_bullet = None
    last_end, last_size, after_leader = None, 0.0, 0.0
    for w in row:
        if w.text and (all(c in BULLETS for c in w.text) or w.text in WEAK_BULLETS and
                       (last_end is None or w.x0 - last_end > GAP * w.size)):
            pending_bullet = (w.x0, w.top, w.x1, w.bottom)
            last_end = None
            continue
        lead = _leader_start(w.text)
        if lead is not None:
            lead_end = w.x1
            # dot leaders ("Widget A ........ $12.00") are not WORDs in real output; they separate LINEs
            if lead > 0:
                head = w.text[:lead]
                frac = len(head) / len(w.text)
                w = PdfWord(head, w.x0, w.x0 + (w.x1 - w.x0) * frac, w.top, w.bottom, w.base, w.size, w.font, w.bold,
                            w.italic, w.tone)
            else:
                last_end, cur, after_leader = None, None, lead_end
                continue
            kind, text = reading_kind(w.text)
            if kind == "w":
                if cur is None or pending_bullet is not None or last_end is None \
                        or w.x0 - last_end > GAP * max(w.size, last_size):
                    cur = _Seg([])
                    segs.append(cur)
                cur.words.append(PdfWord(text, w.x0, w.x1, w.top, w.bottom, w.base, w.size, w.font, w.bold, w.italic, w.tone))
            last_end, cur, after_leader = None, None, lead_end
            continue
        kind, text = reading_kind(w.text)
        if kind == "sep":
            last_end = None
            cur = None
            continue
        if kind == "blank":
            if cur is not None:
                cur.marks.append((w.x0, w.top, w.x1, w.bottom))
            continue
        # a title and a small note at the end of its row ("Service Work Order   No: 4812") are two LINEs
        other_size = last_size and max(w.size, last_size) >= 1.3 * min(w.size, last_size) \
            and w.x0 - (last_end or 0) > 0.6 * max(w.size, last_size)
        if (cur is None or pending_bullet is not None or last_end is None or w.brk or other_size
                or w.x0 - last_end > GAP * max(w.size, last_size)):
            cur = _Seg([])
            cur.leader, after_leader = after_leader, 0.0
            segs.append(cur)
            if pending_bullet is not None:
                cur.marks.append(pending_bullet)
                cur.bullet = True
                pending_bullet = None
        cur.words.append(PdfWord(text, w.x0, w.x1, w.top, w.bottom, w.base, w.size, w.font, w.bold, w.italic, w.tone))
        last_end, last_size = w.x1, w.size
    return [s for s in segs if s.words]


def _line(seg: _Seg) -> _LineOut:
    words = []
    for w in seg.words:
        f = _Font(w.size, w.font, w.bold, w.italic)
        up, down = _ink(w.text, f)
        words.append(_WordOut(w.text, w.x0, w.top, w.x1 - w.x0, w.bottom - w.top, ink=(w.base - up, up + down)))
    out = _LineOut(words)
    out.marks = [(m[0], m[1], m[2] - m[0], m[3] - m[1]) for m in seg.marks]     # (x, y, w, h), as core expects
    out.style = (seg.bold, re.split(r"[-,]", seg.words[0].font)[0], round(seg.size), seg.words[0].tone)
    kinds = [(w.bold, re.split(r"[-,]", w.font)[0], w.tone) for w in seg.words]
    changes = [i for i in range(1, len(kinds)) if kinds[i] != kinds[i - 1]]
    out.turn = changes[0] if len(changes) == 1 else 0
    seg.out = out
    return out


# ----------------------------------------------------------------------------------------------- tables
FIELD_LINE = re.compile(r"^[A-Z0-9][^:]{0,40}:\s+\S")      # "Label: value" in one LINE


def _column_breaks(pg: PdfPage):
    """Text columns: an empty vertical strip (6 pt or wider) beside running text on both sides, over at least 6 rows
    with no word printed across it, is a column gutter for those rows. The columns need not share their baselines, and
    may take only a part of the page. A gap between two words that crosses a gutter always starts a new LINE (real
    Textract splits a two-column page at its 12 pt gutter). pg.gutters: (x0, x1, top, bottom) of each."""
    rows = _rows(pg.words)
    width = int(pg.width) + 1
    pitch = [1.5 * max(w.size for w in r) for r in rows]
    base = [max(w.base for w in r) for r in rows]
    # the rows level with a row: its own, and those of the other column just above and below it
    level = [[k for k in range(max(0, i - 3), min(len(rows), i + 4)) if abs(base[k] - base[i]) <= pitch[i]]
             for i in range(len(rows))]
    lo = [min(w.x0 for k in near for w in rows[k]) for near in level]
    hi = [max(w.x1 for k in near for w in rows[k]) for near in level]

    # per x: the longest stretch of rows with text on both sides and no word across; a row with text on one side only
    # neither counts nor ends it
    state = [[0] * width for _ in rows]             # 1 free with text on both sides, -1 covered
    for i, row in enumerate(rows):
        for x in range(max(0, int(lo[i])), min(width, int(hi[i]) + 1)):
            state[i][x] = 1
        for w in row:
            for x in range(max(0, int(w.x0)), min(width, int(w.x1) + 1)):
                state[i][x] = -1

    def stretches(x: int) -> list:
        out, start, last, n = [], None, 0, 0
        for i in range(len(rows)):
            v = state[i][x]
            if v == 1:
                start, last, n = (i if start is None else start), i, n + 1
            elif v == -1:
                if n >= 6:
                    out.append((n, start, last))
                start, n = None, 0
        return out + ([(n, start, last)] if n >= 6 else [])

    def run(ws: list) -> list:            # the words next to the strip with no gap wider than two letters
        out = ws[:1]
        for a, b in zip(ws, ws[1:]):
            if max(b.x0 - a.x1, a.x0 - b.x1) > 2.0 * a.size:     # the space between them, either order
                break
            out.append(b)
        return out

    def prose(ws: list) -> bool:          # running text: 3+ words, 15% of the page wide
        return len(ws) >= 3 and max(w.x1 for w in ws) - min(w.x0 for w in ws) >= 0.15 * pg.width

    def beside(x0, x1, r0, r1) -> bool:
        """Running text on both sides: enough rows of each, and enough rows level with prose of the other side."""
        mid = (x0 + x1) / 2
        t, b = min(w.top for w in rows[r0]), max(w.bottom for w in rows[r1])
        # a table: rules across the strip row after row, or its checkboxes in it
        if sum(t < h.pos < b and h.a < x0 and h.b > x1 for h in pg.hsegs) >= 3 or \
                sum(x0 <= (c.x0 + c.x1) / 2 <= x1 and t <= c.top <= b for c in pg.checkboxes) >= 2:
            return False
        left = {i for i in range(r0, r1 + 1) if prose(run(sorted((w for w in rows[i] if w.x1 <= mid), key=lambda w: -w.x1)))}
        right = {i for i in range(r0, r1 + 1) if prose(run(sorted((w for w in rows[i] if w.x0 >= mid), key=lambda w: w.x0)))}
        both = sum((i in left and any(k in right for k in level[i])) or (i in right and any(k in left for k in level[i]))
                   for i in range(r0, r1 + 1))
        printed = sum(any(state[i][x] == 1 for x in range(int(x0), int(x1) + 1)) for i in range(r0, r1 + 1))
        # lines at different heights on the two sides are never a table: fewer lines of running text are enough then
        level_rows = sum(any(w.x1 <= mid for w in rows[i]) and any(w.x0 >= mid for w in rows[i]) for i in range(r0, r1 + 1))
        few = 3 if level_rows <= 0.45 * (r1 + 1 - r0) else 5
        return len(left) >= few and len(right) >= few and both >= max(few + 1, 0.5 * printed)

    found: list = []
    options = {x: st for x in range(width) if (st := stretches(x))}
    while options:
        # the x with the longest stretch, widened over its neighbours that are free for (nearly) the same rows
        x, (n, r0, r1) = max(((x, st) for x, sts in options.items() for st in sts), key=lambda o: (o[1][0], -o[0]))

        x0 = x1 = x
        while True:                 # widen by the neighbour that keeps the most rows; give up rows only up to 6 pt
            grown = [(min(e, r1) - max(b, r0), o, max(b, r0), min(e, r1)) for o in (x0 - 1, x1 + 1)
                     for _, b, e in options.get(o, []) if min(e, r1) - max(b, r0) >= 0.8 * (r1 - r0)]
            if not grown:
                break
            kept, o, b, e = max(grown)
            if kept < r1 - r0 and x1 - x0 >= 5:
                break
            x0, x1, r0, r1 = min(x0, o), max(x1, o), b, e
        # the space between a column's numbers or bullets and their text is empty too: too close to a gutter to be one
        near = any(min(abs(x0 - g[1]), abs(g[0] - x1)) < 0.12 * pg.width for g in found
                   if min(g[3], base[r1]) > max(g[2], base[r0]))
        if x1 + 1 - x0 >= 6 and not near and beside(x0, x1 + 1, r0, r1):
            found.append((x0, x1 + 1, min(w.top for w in rows[r0]), max(w.bottom for w in rows[r1])))
        for o in range(x0, x1 + 1):         # used, or no gutter: these rows are done at these x
            rest = [st for st in options.get(o, []) if min(st[2], r1) - max(st[1], r0) < 0]
            if rest:
                options[o] = rest
            else:
                options.pop(o, None)
    pg.gutters = sorted(found)
    for row in rows:
        for a, b in zip(row, row[1:]):
            if any(a.x1 < (x0 + x1) / 2 < b.x0 and top <= b.base <= bottom + 1 for x0, x1, top, bottom in found):
                b.brk = True


def _merge(segs: list, horizontal: bool) -> list:
    out: list = []
    for s in sorted(segs, key=lambda s: s.pos):
        group = [g for g in out if abs(g[0] - s.pos) <= SNAP and s.a <= g[2] + JOIN and g[1] <= s.b + JOIN]
        if group:
            g = group[0]
            g[0], g[1], g[2] = (g[0] + s.pos) / 2, min(g[1], s.a), max(g[2], s.b)
        else:
            out.append([s.pos, s.a, s.b])
    return out


def _cluster(values: list, tol: float = SNAP) -> list:
    out: list = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(g) / len(g) for g in out]


def _grids(pg: PdfPage) -> list:
    """Tables drawn with rulings: connected horizontal and vertical lines give the grid; a missing edge between two
    grid units merges them into one cell."""
    hs, vs = _merge(pg.hsegs, True), _merge(pg.vsegs, False)
    # a shaded header has no line of its own above or below it: its edges are lines of the grid when the grid's vertical
    # lines reach them
    for a, b, top, bottom in rules.bands(pg.fills):
        same = [h for h in hs if abs(h[1] - a) <= 3 and abs(h[2] - b) <= 3]
        if len(same) >= 2 and sum(v[1] <= top + 2 and v[2] >= bottom - 2 and a - 3 <= v[0] <= b + 3 for v in vs) >= 3:
            first = min(h[0] for h in same)
            hs += [[y, a, b] for y in (top, bottom) if y < first - 6 and all(abs(y - h[0]) > 6 for h in hs if h[1] < b and h[2] > a)]
    # one vertical line down the whole page is the rule between two text columns, not a table's border: it would join
    # heading rules and a table it passes through into one grid
    tall = [v for v in vs if v[2] - v[1] >= 0.9 * pg.height]
    if len(tall) == 1:
        vs = [v for v in vs if v is not tall[0]]
    touch = lambda h, v: h[1] - JOIN <= v[0] <= h[2] + JOIN and v[1] - JOIN <= h[0] <= v[2] + JOIN
    seen_h, grids = set(), []
    for i in range(len(hs)):
        if i in seen_h:
            continue
        comp_h, comp_v, todo = {i}, set(), [("h", i)]
        while todo:
            kind, k = todo.pop()
            if kind == "h":
                for j, v in enumerate(vs):
                    if j not in comp_v and touch(hs[k], v):
                        comp_v.add(j)
                        todo.append(("v", j))
            else:
                for j, h in enumerate(hs):
                    if j not in comp_h and touch(h, vs[k]):
                        comp_h.add(j)
                        todo.append(("h", j))
        seen_h |= comp_h
        ys = _cluster([hs[k][0] for k in comp_h])
        xs = _cluster([vs[k][0] for k in comp_v])
        if len(xs) < 2 or len(ys) < 2 or (len(xs) - 1) * (len(ys) - 1) < 2:
            continue
        H = [hs[k] for k in comp_h]
        V = [vs[k] for k in comp_v]

        def covered(segs, pos, a, b):
            need = (b - a) * 0.6
            return any(abs(s[0] - pos) <= SNAP and min(s[2], b) - max(s[1], a) >= need for s in segs)

        nr, nc = len(ys) - 1, len(xs) - 1
        parent = list(range(nr * nc))

        def find(u):
            while parent[u] != u:
                parent[u] = parent[parent[u]]
                u = parent[u]
            return u

        for r in range(nr):
            for c in range(nc):
                if c + 1 < nc and not covered(V, xs[c + 1], ys[r], ys[r + 1]):
                    parent[find(r * nc + c + 1)] = find(r * nc + c)
                if r + 1 < nr and not covered(H, ys[r + 1], xs[c], xs[c + 1]):
                    parent[find((r + 1) * nc + c)] = find(r * nc + c)
        groups = collections.defaultdict(list)
        for u in range(nr * nc):
            groups[find(u)].append(u)
        regions = []
        for units in groups.values():
            rr = [u // nc for u in units]
            cc = [u % nc for u in units]
            regions.append((min(rr), max(rr) + 1, min(cc), max(cc) + 1))
        if len(regions) < 2:
            continue
        grids.append(_Grid(xs, ys, sorted(regions), pg.idx))
    return grids


def _fill_grids(pg: PdfPage) -> list:
    """Tables drawn as cell backgrounds without rulings (Chrome paints every cell's background, white ones too):
    filled boxes that tile a rectangle edge to edge, at least 2 x 2 grid units; a box over several units is a merged
    cell."""
    cand = [f for f in pg.fills if 3.0 <= f.x1 - f.x0 <= 0.95 * pg.width and 3.0 <= f.bottom - f.top <= 0.5 * pg.height]
    n = len(cand)
    parent = list(range(n))

    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    def touching(a, b) -> bool:
        side = (abs(a.x1 - b.x0) <= 1.0 or abs(b.x1 - a.x0) <= 1.0) and \
            min(a.bottom, b.bottom) - max(a.top, b.top) >= 0.6 * min(a.bottom - a.top, b.bottom - b.top)
        stack = (abs(a.bottom - b.top) <= 1.0 or abs(b.bottom - a.top) <= 1.0) and \
            min(a.x1, b.x1) - max(a.x0, b.x0) >= 0.6 * min(a.x1 - a.x0, b.x1 - b.x0)
        return side or stack

    order = sorted(range(n), key=lambda i: (cand[i].top, cand[i].x0))
    for k, i in enumerate(order):
        for j in order[k + 1:]:
            if cand[j].top > cand[i].bottom + 1.0:
                break
            if touching(cand[i], cand[j]):
                parent[find(j)] = find(i)
    comps = collections.defaultdict(list)
    for i in range(n):
        comps[find(i)].append(cand[i])
    grids = []
    for fs in comps.values():
        if len(fs) < 4:
            continue
        xs = _cluster([v for f in fs for v in (f.x0, f.x1)], 1.5)
        ys = _cluster([v for f in fs for v in (f.top, f.bottom)], 1.5)
        nr, nc = len(ys) - 1, len(xs) - 1
        if nr < 2 or nc < 2:
            continue
        idx = lambda vals, v: min(range(len(vals)), key=lambda i: abs(vals[i] - v))
        owner = {}
        for f in sorted(fs, key=lambda f: (f.x1 - f.x0) * (f.bottom - f.top)):
            r0, r1, c0, c1 = idx(ys, f.top), idx(ys, f.bottom), idx(xs, f.x0), idx(xs, f.x1)
            for r in range(r0, r1):
                for c in range(c0, c1):
                    owner.setdefault((r, c), (r0, r1, c0, c1))
        if len(owner) < 0.95 * nr * nc:
            continue                                  # not a tiling: shaded bands or boxes, not a table
        regions = sorted(set(owner.values()))
        if len(regions) < 4:
            continue
        grids.append(_Grid(xs, ys, regions, pg.idx))
    return grids


def _gutter_xs(segs: list, starts: list, left: float, right: float) -> list:
    """Column boundaries of a borderless table in the middle of the gap between two columns' text (as real Textract
    draws the cells), or just left of a column's start where the columns' text overlaps."""
    cols: list = [[] for _ in starts]
    for s in segs:
        k = max((i for i in range(len(starts)) if s.x0 >= starts[i] - 4.0), default=0)
        cols[k].append(s)
    xs = [left]
    for k in range(1, len(starts)):
        # dot leaders belong to the cell on their left (real Textract ends that cell where the leader ends)
        a = max([s.x1 for s in cols[k - 1]] + [s.leader for s in cols[k] if s.leader], default=None)
        b = min((s.x0 for s in cols[k]), default=starts[k])
        xs.append((a + b) / 2 if a is not None and a < b else starts[k] - 2.0)
    return xs + [right]


def _header_only(xs: list, body_words: list, nrows: int) -> list:
    """A column that only the header row prints in is the first word of a two-word header ("Reorder point" over
    right-aligned figures): it belongs to the column right of it."""
    if nrows < 3:
        return xs
    xs = list(xs)
    centres = [(w.x0 + w.x1) / 2 for w in body_words]
    k = 0
    while k < len(xs) - 2:
        if not any(xs[k] <= c < xs[k + 1] for c in centres):
            del xs[k + 1]
        else:
            k += 1
    return xs


def _snap_to_rules(xs: list, ys: list, block: list, pg: PdfPage) -> tuple:
    """Horizontal rules of a borderless table (rows separated by lines, a rule under the header, rules above and below
    the table): row boundaries move onto the rule in their gap, and the table's sides onto the rules' ends."""
    left, right = xs[0], xs[-1]
    width = right - left
    rules = [h for h in pg.hsegs if min(h.b, right) - max(h.a, left) >= 0.6 * width]
    if not rules:
        return xs, ys
    tops = [min(w.top for w in r) for r, _ in block]
    bottoms = [max(w.bottom for w in r) for r, _ in block]
    out = list(ys)
    lo = [tops[0] - 14.0] + bottoms[:-1]           # each boundary's gap: above the first row, between rows, below
    hi = [tops[0]] + tops[1:]
    for k in range(len(ys)):
        a, b = (lo[k], hi[k]) if k < len(ys) - 1 else (bottoms[-1], bottoms[-1] + 14.0)
        near = [h for h in rules if a - 0.5 <= h.pos <= b + 0.5]
        if near:
            out[k] = min(near, key=lambda h: abs(h.pos - ys[k])).pos
    used = [h for h in rules if any(abs(h.pos - y) <= 0.01 for y in out)]
    if used:
        xs = [min(h.a for h in used)] + list(xs[1:-1]) + [max(h.b for h in used)]
    return xs, out


def _band_grids(pg: PdfPage, taken: list) -> list:
    """Tables marked only by shaded row bands (zebra rows, a shaded header, no rulings): full-width filled bands with
    the same left and right edges, one under another; each band is a row and so is each text row between two bands.
    Columns start where the first row's LINEs start (the header row)."""
    bands = [f for f in pg.fills if f.x1 - f.x0 >= 0.4 * pg.width and 6.0 <= f.bottom - f.top <= 80.0]
    groups = collections.defaultdict(list)
    for f in bands:
        groups[(round(f.x0), round(f.x1))].append(f)
    grids = []
    for fs in groups.values():
        fs.sort(key=lambda f: f.top)
        runs, cur = [], [fs[0]]
        for f in fs[1:]:
            gap = f.top - cur[-1].bottom
            if -1.0 <= gap <= 1.6 * max(b.bottom - b.top for b in cur[-2:]) + 2.0:
                cur.append(f)
            else:
                runs.append(cur)
                cur = [f]
        runs.append(cur)
        for run in runs:
            if len(run) < 3:
                continue
            ys = [run[0].top]
            for a, b in zip(run, run[1:]):
                ys.append(a.bottom)
                if b.top - a.bottom > 3.0:
                    ys.append(b.top)
            ys.append(run[-1].bottom)
            x0, x1 = run[0].x0, run[0].x1
            # an unshaded last row under the last band (an odd number of zebra rows): text right below it, within a
            # row height, in two or more of the band's text columns
            pitch = statistics.median(b - a for a, b in zip(ys, ys[1:]))
            below = [w for w in pg.words if x0 <= (w.x0 + w.x1) / 2 <= x1 and
                     run[-1].bottom <= w.top and w.bottom <= run[-1].bottom + 1.3 * pitch]
            if below and min(w.top for w in below) - run[-1].bottom <= 0.6 * pitch and \
                    len(_segments(sorted(below, key=lambda w: w.x0))) >= 2:
                ys.append(max(w.bottom for w in below) + (min(w.top for w in below) - run[-1].bottom))
            ys = _cluster(ys, 1.0)
            inside = [w for w in pg.words if x0 <= (w.x0 + w.x1) / 2 <= x1 and ys[0] <= w.cy <= ys[-1]]
            head = [w for w in inside if w.cy < ys[1]]
            if not head:
                continue
            hsegs = [sg for row in _rows(head) for sg in _segments(row)]
            starts = sorted(sg.x0 for sg in hsegs)
            if len(starts) < 2:
                continue
            # a band run is a table only when every text row has text in two or more columns somewhere
            body = [sg for row in _rows(inside) for sg in _segments(row)]
            xs = _gutter_xs(body, starts, x0, x1)
            xs = _header_only(xs, [w for w in inside if w.cy >= ys[1]], len(ys) - 1)
            g = _Grid(xs, ys, [(r, r + 1, c, c + 1) for r in range(len(ys) - 1) for c in range(len(xs) - 1)], pg.idx)
            if any(_overlap(g.box, t.box) for t in taken):
                continue
            filled = sum(1 for r in range(len(ys) - 1)
                         if len({next((c for c in range(len(xs) - 1) if w.x0 < xs[c + 1]), 0)
                                 for w in inside if ys[r] <= w.cy < ys[r + 1]}) >= 2)
            if filled >= 0.6 * (len(ys) - 1):
                grids.append(g)
    return grids


def _aligned_grids(rows: list, pg: PdfPage, taken: list) -> list:
    """Borderless tables: two or more consecutive rows of two or more LINEs that share columns: a LINE belongs to a
    column when its left edge or its right edge (right-aligned figures) lines up with the column's."""
    cand = []
    last_segs = None
    for row in rows:
        segs = _segments(row)
        # "Requested by: ........ Jane Doe": a form field; real Textract splits the LINEs but makes no table
        if any(b.leader and a.text.rstrip().endswith(":") for a, b in zip(segs, segs[1:])):
            segs = segs[:1]
        # cells centred vertically: one table row prints as visual lines closer together than any two lines of text
        # (under 0.9 font sizes) in different columns; they are one row of the table
        if cand and last_segs and min(w.base for w in row) - max(w.base for w in cand[-1][0]) < 0.9 * min(
                w.size for w in row) and not any(min(a.x1, b.x1) > max(a.x0, b.x0) for a in segs for b in last_segs):
            cand[-1] = (cand[-1][0] + row, sorted(cand[-1][1] + segs, key=lambda s: (s.x0, s.top)))
        else:
            cand.append((row, segs))
        last_segs = segs
    grids, i, done = [], 0, 0
    while i < len(cand):
        row, segs = cand[i]
        if len(segs) < 2 or any(s.bullet for s in segs):
            i += 1
            continue
        block = [(row, segs)]
        cols = [(s.x0, s.x1) for s in segs]

        def col_of(s) -> Optional[int]:
            return next((k for k, (c0, c1) in enumerate(cols) if abs(s.x0 - c0) <= 4.0 or abs(s.x1 - c1) <= 4.0), None)

        def section(s) -> bool:
            # a bold one-LINE row at the first column ("Fasteners") between rows of the table: a merged section row
            # (a larger one, or one with a rule right under it, is the heading of the next part of the page)
            return s.bold and abs(s.x0 - cols[0][0]) <= 4.0 and len(s.words) <= 6 and not s.bullet and s.size <= 1.08 * max(w.size for w in block[-1][0]) \
                and not (s.size > 1.02 * max(w.size for w in block[-1][0]) and any(0 <= h.pos - s.base <= 0.8 * s.size and h.b - h.a >= 0.5 * pg.width for h in pg.hsegs))

        def fits(r_a, r_b) -> bool:
            gap = min(w.base for w in r_b) - max(w.base for w in r_a)
            size = max(w.size for w in r_b)
            if 0 < gap <= 3.2 * size:
                return True
            # tall rows of a table ruled with horizontal lines only: a rule between the two rows, under all their text
            if 0 < gap <= 8.0 * size:
                lo, hi = max(w.bottom for w in r_a), min(w.top for w in r_b)
                x0, x1 = min(w.x0 for w in r_a + r_b), max(w.x1 for w in r_a + r_b)
                return any(lo - 1.0 <= h.pos <= hi + 1.0 and h.a <= x0 + 2.0 and h.b >= x1 - 2.0 for h in pg.hsegs)
            return False

        def matches(ss) -> bool:
            shared = sum(col_of(s) is not None for s in ss)
            return len(ss) >= 2 and shared >= 2 and shared >= len(ss) - 1

        spanning: set = set()                       # ids of section-row LINEs (merged across the table)
        j = i + 1
        while j < len(cand):
            r2, s2 = cand[j]
            prev = block[-1][0]
            if len(s2) == 1 and section(s2[0]) and j + 1 < len(cand) and fits(prev, r2) \
                    and fits(r2, cand[j + 1][0]) and matches(cand[j + 1][1]):
                spanning.add(id(s2[0]))
                block.append((r2, s2))
                j += 1
                continue
            # a second line of the first cell (a dish's description under its name): tight under the row, in the first
            # column, not bold, and the table goes on after it (or, at its end, in a smaller font)
            if len(s2) == 1 and abs(s2[0].x0 - cols[0][0]) <= 4.0 and not s2[0].bold and not s2[0].bullet \
                    and 0 < min(w.base for w in r2) - max(w.base for w in prev) <= 1.6 * max(w.size for w in prev) \
                    and ((j + 1 < len(cand) and fits(r2, cand[j + 1][0]) and matches(cand[j + 1][1]))
                         or s2[0].size < 0.95 * min(w.size for w in prev)) and len(block[-1][1]) >= 2:
                block[-1] = (block[-1][0] + r2, block[-1][1] + s2)
                j += 1
                continue
            if not fits(prev, r2) or not matches(s2):
                break
            cols += [(s.x0, s.x1) for s in s2 if col_of(s) is None]
            block.append((r2, s2))
            j += 1
        if len(block) >= 2:
            members = collections.defaultdict(list)
            for _, ss in block:
                for s in ss:
                    if id(s) not in spanning:
                        members[col_of(s)].append(s)
            # a header row above, aligned differently (left-aligned headers over right-aligned figures): its LINEs
            # fall into the columns in order, each starting after the previous column's text ends; a section row may
            # sit between the header and the first data row
            up, pre = i - 1, None
            if up >= done and up >= 1 and len(cand[up][1]) == 1 and section(cand[up][1][0]) and fits(cand[up][0], row):
                pre, up = cand[up], up - 1
            if up >= 0 and up >= done:
                hrow, hsegs = cand[up]
                spans = sorted((min(s.x0 for s in v), max(s.x1 for s in v), k) for k, v in members.items())
                gap = min(w.base for w in (pre[0] if pre else row)) - max(w.base for w in hrow)
                if (max(2, len(spans) - 1) <= len(hsegs) <= len(spans) and not any(s.bullet for s in hsegs)
                        and 0 < gap <= 4.5 * max(w.size for w in row)):
                    picked, ok = [], True
                    for s in hsegs:
                        k = next((n for n, (a, b, _) in enumerate(spans)
                                  if s.x0 <= b and (n == 0 or s.x0 >= spans[n - 1][1] - 1.0)), None)
                        if k is None or (picked and k <= picked[-1]):
                            ok = False
                            break
                        picked.append(k)
                    if ok:
                        for s, k in zip(hsegs, picked):
                            members[spans[k][2]].append(s)
                        if pre is not None:
                            spanning.add(id(pre[1][0]))
                            block.insert(0, pre)
                        block.insert(0, (hrow, hsegs))
            # column starts: the leftmost edge of each column's LINEs (left-aligned ones share it anyway)
            starts = sorted(min(s.x0 for s in v) for v in members.values())
            if any(b - a <= 4.0 for a, b in zip(starts, starts[1:])):
                starts = _cluster([s.x0 for _, ss in block for s in ss], 4.0)
            # an empty strip through every row is a column gap even when it is narrower than the gap that splits a
            # LINE ("600 In Stock": 12 pt between a right-aligned figure and the next column's text)
            bw = [w for _, ss in block for s in ss if id(s) not in spanning for w in s.words]
            size = statistics.median(w.size for w in bw)
            cover: list = []
            for a, b in sorted((w.x0, w.x1) for w in bw):
                if cover and a <= cover[-1][1] + 0.5:
                    cover[-1][1] = max(cover[-1][1], b)
                else:
                    cover.append([a, b])
            segs_blk = [s for _, ss in block for s in ss if id(s) not in spanning]
            for (_, a1), (b0, _) in zip(cover, cover[1:]):
                if b0 - a1 >= max(6.0, 0.8 * size) and not any(a1 - 4.0 <= st <= b0 + 4.0 for st in starts) \
                        and any(s.x0 < a1 and s.x1 > b0 for s in segs_blk):
                    starts.append(b0)
            starts.sort()
            # two columns of running text are not a table: some column must hold short cells
            widths = [sorted(s.x1 - s.x0 for s in v) for v in members.values()]
            short = any(v[len(v) // 2] < 0.3 * pg.width for v in widths)
            # columns of running text (a newsletter in three columns) are not a table: every column's LINEs hold a
            # median of five words or more (and there are no blanks to fill in)
            words_per = [sorted(len(s.words) for s in v) for v in members.values()]
            # rules under (nearly) every row, across all the columns: a table, however long its cells are
            left_edge, right_edge = min(s.x0 for _, ss in block for s in ss), max(s.x1 for _, ss in block for s in ss)
            ruled = sum(any(max(w.bottom for w in a) - 2.0 <= h.pos <= min(w.top for w in b) + 2.0 and h.a <= left_edge + 2.0
                            and h.b >= right_edge - 2.0 for h in pg.hsegs)
                        for (a, _), (b, _) in zip(block, block[1:])) >= max(2, 0.7 * (len(block) - 1))
            if len(block) >= 4 and all(v[len(v) // 2] >= 5 for v in words_per) and not ruled and \
                    not any(s.marks or BLANK.search(s.text) for _, ss in block for s in ss):
                short = False
            tops, ends = min(w.top for r, _ in block for w in r), max(w.bottom for r, _ in block for w in r)
            gut = [(g0, g1) for g0, g1, t, b in getattr(pg, "gutters", []) if min(b, ends) - max(t, tops) >= 0.5 * (ends - tops)]
            if gut and all(any(g0 - 8.0 <= st <= g1 + 8.0 for g0, g1 in gut) for st in starts[1:]):
                short = False                     # its columns are the page's text columns
            if gut and short:
                # running text in the page's text columns, with indented list items and short last lines among it:
                # at least half of the LINEs reach the right edge of their text column (a table's cells do not)
                mids = [(g0 + g1) / 2 for g0, g1 in gut]
                col = lambda s: sum(s.x0 > m for m in mids)
                segs_gut = [s for _, ss in block for s in ss]
                ext: dict = {}
                for s in segs_gut:
                    lo, hi = ext.get(col(s), (s.x0, s.x1))
                    ext[col(s)] = (min(lo, s.x0), max(hi, s.x1))
                reach = sum(s.x1 >= ext[col(s)][1] - 0.15 * (ext[col(s)][1] - ext[col(s)][0]) for s in segs_gut)
                if len(ext) >= 2 and len(block) >= 4 and reach >= 0.5 * len(segs_gut) and \
                        not any((s.marks and not s.bullet) or BLANK.search(s.text) for s in segs_gut):
                    short = False
            # two side-by-side text blocks (shipper | consignee, two addresses) are text columns: two columns of wide
            # LINEs, the second starting at the middle of the page
            first_segs, rest_segs = block[0][1], [s for _, ss in block[1:] for s in ss]
            if len(first_segs) == 2 and abs(first_segs[1].x0 - pg.width / 2) <= 0.12 * pg.width and \
                    not any(s.marks or BLANK.search(s.text) for _, ss in block for s in ss) and \
                    not ruled and all(s.bold for s in first_segs) and not any(s.bold for s in rest_segs):
                short = False
            # form fields set in columns ("Legal Name: Rachel Thornton" | "Business Name: Thornton Logistics"): every
            # LINE is a label with its value; and a group of checkbox options in columns: every LINE follows a box.
            # Real output has no table for either (round 14: 3 of 3)
            segs_form = [s for _, ss in block for s in ss if id(s) not in spanning]
            labelled = sum(bool(FIELD_LINE.match(s.text)) for s in segs_form)
            boxed = sum(any(0 <= s.x0 - cb.x1 <= 2.0 * s.size and cb.top - 2.0 <= (s.top + s.bottom) / 2 <= cb.bottom + 2.0
                            for cb in pg.checkboxes) for s in segs_form)
            if max(labelled, boxed) >= 0.8 * len(segs_form):
                short = False
            # KPI cards: rows of small labels over rows of large figures (one line 1.3 times the size of another)
            # are not a table in real output
            sizes = [statistics.median(s.size for s in ss) for _, ss in block]
            if len(block) <= 6 and max(sizes) >= 1.3 * min(sizes):
                short = False
            if len(starts) >= 2 and short:
                top = min(w.top for r, _ in block for w in r) - 2.0
                bottom = max(w.bottom for r, _ in block for w in r) + 2.0
                segs_all = [s for _, ss in block for s in ss if id(s) not in spanning]
                xs = _gutter_xs(segs_all, starts, starts[0] - 2.0, max(s.x1 for s in segs_all) + 2.0)
                ys = [top]
                for (r1, _), (r2, _) in zip(block, block[1:]):
                    ys.append((max(w.bottom for w in r1) + min(w.top for w in r2)) / 2)
                ys.append(bottom)
                xs, ys = _snap_to_rules(xs, ys, block, pg)
                # a column no word falls in is a gap the strip test opened, not a column (real tables: none empty)
                centres = [(w.x0 + w.x1) / 2 for _, ss in block for s in ss for w in s.words]
                keep = [k for k in range(len(xs) - 1) if any(xs[k] <= c < xs[k + 1] for c in centres)]
                if len(keep) < len(xs) - 1:
                    xs = [xs[0]] + [xs[k] for k in keep[1:]] + [xs[-1]]
                xs = _header_only(xs, [w for _, ss in block[1:] for s in ss if id(s) not in spanning for w in s.words],
                                  len(block))
                nc = len(xs) - 1
                regions = []
                for r, (_, ss) in enumerate(block):
                    if len(ss) == 1 and id(ss[0]) in spanning:
                        regions.append((r, r + 1, 0, nc))
                    else:
                        regions += [(r, r + 1, c, c + 1) for c in range(nc)]
                g = _Grid(xs, ys, regions, pg.idx)
                if not any(_overlap(g.box, t.box) for t in taken):
                    grids.append(g)
                    done = j
        i = j if len(block) >= 2 else i + 1
    return grids


def _by_column(rows: list, gutters: list) -> list:
    """The rows of a page in two text columns, column by column: no table reaches over the gutter between them."""
    tall = [g for g in gutters if rows and g[3] - g[2] >= 0.5 * (max(w.bottom for w in rows[-1]) - min(w.top for w in rows[0]))]
    if len(tall) != 1:
        return [rows]
    x0, x1, top, bottom = tall[0]
    level = [r for r in rows if top - 1 <= r[0].base <= bottom + 1]
    rest = [r for r in rows if not (top - 1 <= r[0].base <= bottom + 1)]
    left = [[w for w in r if w.x1 <= (x0 + x1) / 2 + 2] for r in level]
    right = [[w for w in r if w.x1 > (x0 + x1) / 2 + 2] for r in level]
    return [c for c in (rest, [r for r in left if r], [r for r in right if r]) if c]


def _combs(grids: list, pg: PdfPage) -> list:
    """Rows of small empty squares, one letter each ("Sort code [ ][ ] [ ][ ] [ ][ ]"): one space to write in, not a table."""
    small = [g for g in grids if len(g.ys) == 2 and all(b - a <= 26 for a, b in zip(g.xs, g.xs[1:])) and not any(_inside(w, g.box) for w in pg.words)]
    out: list = []
    for g in sorted(small, key=lambda g: (round(g.ys[0]), g.xs[0])):
        if out and abs(out[-1][1] - g.ys[0]) < 1 and g.xs[0] - out[-1][0] - out[-1][2] <= 14:
            out[-1][2] = g.xs[-1] - out[-1][0]
        else:
            out.append([g.xs[0], g.ys[0], g.xs[-1] - g.xs[0], g.ys[1] - g.ys[0], True])
    return [tuple(c) for c in out]


def _writing_spaces(pg: PdfPage, tables: list) -> list:
    """Where a form is to be filled in: drawn boxes one line high, and single lines ("Seal No. ______")."""
    out = []
    hs = [h for h in _merge(pg.hsegs, True) if 30 <= h[2] - h[1] <= 0.9 * pg.width]
    free = lambda x0, y0, x1, y1: not any(_overlap((x0, y0, x1, y1), t) for t in tables)
    used = set()
    for i, (y0, a, b) in enumerate(hs):
        for j, (y1, c, d) in enumerate(hs):
            if 9 <= y1 - y0 <= 32 and abs(a - c) <= 2 and abs(b - d) <= 2 and free(a, y0, b, y1) and all(
                    any(abs(v.pos - x) <= 2 and v.a <= y0 + 2 and v.b >= y1 - 2 for v in pg.vsegs) for x in (a, b)):
                out.append((a, y0, b - a, y1 - y0, True))
                used |= {i, j}
    for i, (y, a, b) in enumerate(hs):
        if i not in used and b - a <= 0.75 * pg.width and free(a, y - 1, b, y + 1):
            out.append((a, y - 12, b - a, 12, False))
    return out


def _inside_word(w: _WordOut, s: "_Seg") -> bool:
    return s.out is not None and w in s.out.words


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(w, box) -> bool:
    cx, cy = (w.x0 + w.x1) / 2, (w.top + w.bottom) / 2
    return box[0] - 1 <= cx <= box[2] + 1 and box[1] - 1 <= cy <= box[3] + 1


# ----------------------------------------------------------------------------------------------- page layout
class _PdfLayout:
    def __init__(self, pdf_pages: list):
        self.src = pdf_pages
        self.pages: list = []
        sizes = collections.Counter()
        for p in pdf_pages:
            for w in p.words:
                sizes[round(w.size * 2) / 2] += len(w.text)
        self.body_size = sizes.most_common(1)[0][0] if sizes else 11.0
        self.title_used = False
        self.group_ids = iter(range(1, 1 << 30))

    # zones ------------------------------------------------------------------------------------
    def _zone_keys(self) -> collections.Counter:
        """How many pages print each header/footer candidate (same band, same height, digits masked)."""
        seen = collections.Counter()
        for p in self.src:
            keys = set()
            for row in _rows(p.words):
                for s in _segments(row):
                    k = self._key(s, p)
                    if k:
                        keys.add(k)
            seen.update(keys)
        return seen

    @staticmethod
    def _key(s: _Seg, p: PdfPage):
        """Header/footer candidate: band, distance from that page edge (so portrait and landscape pages agree), text
        with digits masked."""
        band = "head" if s.bottom <= 0.16 * p.height else "foot" if s.top >= 0.85 * p.height else None
        if band is None:
            return None
        edge = s.top if band == "head" else p.height - s.bottom
        return band, round(edge / 4), re.sub(r"\d+", "#", s.text.lower())

    def _letterhead(self) -> set:
        """Tops of the rows of a letterhead on page 1: the rows at the top of the page (above 15% of its height) down
        to the last one with contact details (an address, phone, e-mail), when the page goes on below them; real
        Textract makes them LAYOUT_HEADER (5 of 6 letterheads)."""
        if not self.src:
            return set()
        p = self.src[0]
        rows = _rows(p.words)
        top = [r for r in rows if max(w.bottom for w in r) <= 0.15 * p.height]
        last = max((k for k, r in enumerate(top) if CONTACT.search(" ".join(w.text for w in r))), default=None)
        if last is None or last + 1 >= len(rows) or last > 5:
            return set()
        # the document's title comes after a letterhead and is at least as large as its largest line; a title above
        # a contact line (a form's issuer under its title) is not a letterhead
        big = max(w.size for r in top[:last + 1] for w in r)
        if not any(max(w.size for w in r) >= big - 0.5 for r in rows[last + 1:]):
            return set()
        return {round(min(w.top for w in r), 1) for r in top[:last + 1]}

    def _row_zone(self, segs: list, p: PdfPage, repeats: collections.Counter) -> str:
        """A visual row is header or footer only when all its LINEs are; a row of three or more LINEs is a table row
        unless every LINE of it repeats on other pages."""
        if p.idx == 0 and segs and round(min(s.top for s in segs), 1) in self.letter_tops:
            return "head"
        if len(segs) >= 3 and not (len(self.src) > 1 and all(repeats[self._key(s, p)] >= 2 for s in segs
                                                               if self._key(s, p))):
            return "body"
        zones = {self._zone(s, p, repeats) for s in segs}
        return "body" if ("body" in zones or not zones) else zones.pop()

    def _zone(self, s: _Seg, p: PdfPage, repeats: collections.Counter) -> str:
        k = self._key(s, p)
        if k is None:
            return "body"
        band = k[0]
        if len(self.src) > 1 and repeats[k] >= 2:
            return band
        if PAGE_NO.match(s.text) and (s.top >= 0.88 * p.height or s.bottom <= 0.08 * p.height):
            return band
        # footnotes: small print at the foot of the page (real Textract: LAYOUT_FOOTER)
        if band == "foot" and s.size <= 0.92 * self.body_size:
            return band
        # by position alone only on a single page or page 1 (real headers on single pages end above 7.5% of the page,
        # titles below it); on later pages a line at the top is a heading or list item that moved there
        if len(self.src) == 1 or p.idx == 0:
            # a large line up there is the document's title (ReportLab sets a 15 pt title at 6.9% of the page)
            if band == "head" and s.bottom <= 0.075 * p.height and s.size < 1.15 * self.body_size:
                return "head"
            if band == "foot" and s.top >= 0.93 * p.height:
                return "foot"
        return "body"

    # build ------------------------------------------------------------------------------------
    def run(self) -> list:
        for p in self.src:
            _column_breaks(p)
            boxes = [s for s in _writing_spaces(p, []) if s[4]]         # what stands in a box is a LINE of its own
            for row in _rows(p.words) if boxes else []:
                for a, b in zip(row, row[1:]):
                    if any(y <= b.cy <= y + h and a.x1 <= x + 1 and b.x0 >= x - 1 and b.x0 <= x + w for x, y, w, h, _ in boxes):
                        b.brk = True
        repeats = self._zone_keys()
        self.letter_tops = self._letterhead()
        prev_grid = None
        for p in self.src:
            page = _Page(p.idx, _Sect(p.width, p.height), p.idx + 1, 0, p.idx == 0)
            self.pages.append(page)
            ruled = _grids(p)
            # a ruled box of one column is not a table (real Textract: 0 of 182 tables have one column); text in
            # aligned columns inside such a frame is a borderless table, found below like any other
            frames = [g for g in ruled if len(g.xs) <= 2]
            self.frames = frames
            ruled = [g for g in ruled if len(g.xs) > 2]
            combs = _combs(ruled, p)
            ruled = [g for g in ruled if not any(c[0] - 1 <= g.xs[0] and g.xs[-1] <= c[0] + c[2] + 1 and abs(c[1] - g.ys[0]) < 1 for c in combs)]
            for g in ruled:
                g.ys, g.regions = rules.split_rows(g.xs, g.ys, g.regions, p.words, _rows)
            ruled += [g for g in _fill_grids(p) if not any(_overlap(g.box, r.box) for r in ruled)]
            ruled += [_Grid(xs, ys, regions, p.idx) for xs, ys, regions in rules.find(
                _merge(p.hsegs, True), p.fills, p.words, _rows, p.gutters, [g.box for g in ruled], p.checkboxes)]
            ruled += _band_grids(p, ruled)
            rest = [w for w in p.words if not any(_inside(w, g.box) for g in ruled)]
            body_rows = [row for row in _rows(rest) if self._row_zone(_segments(row), p, repeats) == "body"]
            # text in a frame forms a table only with text of the same frame (four label boxes are not a table)
            in_frame = lambda w: next((k for k, f in enumerate(frames) if _inside(w, f.box)), None)
            free = []
            for k in [None] + list(range(len(frames))):
                part = [[w for w in row if in_frame(w) == k] for row in body_rows]
                for column in _by_column([r for r in part if r], p.gutters):
                    free += _aligned_grids(column, p, ruled + free)
            # LINEs outside ruled tables, by zone (a borderless table's text is also running text for LAYOUT)
            segs_by_zone = {"head": [], "body": [], "foot": []}
            for row in _rows(rest):
                segs = _segments(row)
                z = self._row_zone(segs, p, repeats)
                for s in segs:
                    page.lines[z].append(_line(s))
                    segs_by_zone[z].append(s)
            page.spaces = _writing_spaces(p, [g.box for g in ruled]) + combs
            self.spaces = page.spaces
            page.signatures = [(a, t, b - a, e - t) for a, t, b, e in p.signatures]
            self.cb_used = set()
            tables = []
            for g in sorted(ruled + free, key=lambda g: (g.ys[0], g.xs[0])):
                if any(g is f for f in free):
                    tables.append(self._free_table(g, p, page, segs_by_zone["body"]))
                else:
                    # only the page's first table can continue a table from the page before
                    tables.append(self._table(g, p, page, prev_grid if not any(t["ruled"] for t in tables) else None))
            prev_grid = next((t for t in reversed(tables) if t["ruled"]), None)
            page.sels = [self._selection(cb) for cb in p.checkboxes if id(cb) not in self.cb_used]
            # a borderless label/value grid is running text for LAYOUT; a borderless data table or signature grid
            # gets its own layout blocks, like a ruled one
            kv = [t["grid"] for t in tables if t["kind"] == "kv"]
            own = [t for t in tables if t["kind"] in ("data", "form") and not t["ruled"]]
            taken = {id(s) for t in own for s in segs_by_zone["body"] if _inside(s, t["box"])}
            # paragraphs and roles
            body = self._paragraphs(self._units([s for s in segs_by_zone["body"] if id(s) not in taken], kv), p.gutters)
            paras = {"body": body}
            self.beside = self._beside(segs_by_zone["body"], p.gutters)
            for z in ("head", "foot"):
                paras[z] = self._paragraphs([_Unit([s]) for s in segs_by_zone[z]])
            for z in ("head", "foot"):
                for para, _ in paras[z]:
                    text = " ".join(s.text for s in para)
                    kind = "PAGE_NUMBER" if PAGE_NO.match(text) else ("HEADER" if z == "head" else "FOOTER")
                    page.recs[z].append(_Rec(kind, [s.out for s in para]))
            items = [("p", pa) for pa in body] + [("t", t) for t in tables if t["ruled"] or t["kind"] != "kv"]
            items += [("f", im) for im in p.images if (im[2] - im[0]) >= 12 and (im[3] - im[1]) >= 12]
            kinds = {}
            for kind, it in self._reading_order(items, p):
                if kind == "p":
                    recs = self._para_recs(it[0], p, it[1])
                    kinds[id(it[0])] = recs[0].kind
                    page.recs["body"].extend(recs)
                elif kind == "t":
                    page.recs["body"].extend(self._table_recs(it))
                else:
                    page.recs["body"].append(_Rec("FIGURE", [], (it[0], it[1], it[2] - it[0], it[3] - it[1])))
            self._mark_form_runs(page.recs["body"])
            self._titles_and_footers([(pa, kinds.get(id(pa), "TEXT")) for pa, _ in body], paras["head"], tables, page)
        return self.pages

    def _table(self, g: _Grid, p: PdfPage, page: _Page, prev):
        words = [w for w in p.words if _inside(w, g.box)]
        info = TableInfo()
        first = True
        if prev is not None and prev["grid"].page == g.page - 1 and len(prev["grid"].xs) == len(g.xs) and \
                all(abs(a - b) <= 2.0 for a, b in zip(prev["grid"].xs, g.xs)) and g.ys[0] <= 0.25 * p.height:
            info, first = prev["out"].info, False
            prev["out"].last = False
        cells, lines = [], []
        unit_of = {}
        for k, (r0, r1, c0, c1) in enumerate(g.regions):
            for r in range(r0, r1):
                for c in range(c0, c1):
                    unit_of[(r, c)] = k
        by_region = collections.defaultdict(list)
        for w in words:
            cx, cy = (w.x0 + w.x1) / 2, (w.top + w.bottom) / 2
            r = max(0, min(len(g.ys) - 2, next((i for i in range(len(g.ys) - 1) if cy < g.ys[i + 1]), len(g.ys) - 2)))
            c = max(0, min(len(g.xs) - 2, next((i for i in range(len(g.xs) - 1) if cx < g.xs[i + 1]), len(g.xs) - 2)))
            by_region[unit_of.get((r, c), 0)].append(w)
        for k, (r0, r1, c0, c1) in enumerate(g.regions):
            x, y = g.xs[c0], g.ys[r0]
            w_, h_ = g.xs[c1] - x, g.ys[r1] - y
            cell = _CellOut(x, y, w_, h_, r0, r1 - r0, False, None)
            cell_words = by_region.get(k, [])
            for row in _rows(cell_words):
                for s in _segments(row):
                    out = _line(s)
                    page.lines["body"].append(out)
                    lines.append(out)
                    cell.words.extend(out.words)
            texts = [w for w in cell_words if w.text.strip()]
            cell.bold = bool(texts) and all(w.bold for w in texts)
            area = max(w_ * h_, 1.0)
            cell.shaded = any(f.tinted and max(0.0, min(f.x1, x + w_) - max(f.x0, x)) *
                              max(0.0, min(f.bottom, y + h_) - max(f.top, y)) >= 0.5 * area for f in p.fills)
            for cb in p.checkboxes:
                if x <= (cb.x0 + cb.x1) / 2 <= x + w_ and y <= (cb.top + cb.bottom) / 2 <= y + h_:
                    cell.sels.append(self._selection(cb))
                    self.cb_used.add(id(cb))
            cells.append(cell)
        to = _TableOut(info, cells, list(g.ys), first, True, lines)
        if not first and prev is not None:
            a = [_cell_key(c) for c in prev["out"].cells if c.row == 0]
            b = [_cell_key(c) for c in cells if c.row == 0]
            if a and a == b:
                info.first_row_styled = True
                for c in prev["out"].cells + cells:
                    if c.row == 0:
                        c.header = True
        page.tables.append(to)
        texts = " ".join(w.text for w in words)
        # a signature table: two columns with blanks to fill in; one with three or more labelled columns ("Role |
        # Approver Name | Signature | Date") is an ordinary table with a header row in real output (2 of 2)
        form = bool(BLANK.search(texts)) and len(g.xs) - 1 <= 2
        if form and not _party_row(cells):
            # a two-column signature table has no column header row in real output, even with a bold first row (7 of
            # 9); one whose first row names the parties by company name has one (as in the .docx simulator)
            for c in cells:
                c.bold = c.shaded = False
        return {"grid": g, "out": to, "lines": lines, "form": form, "page": page,
                "box": g.box, "cells": cells, "ruled": True, "kind": "form" if form else "data"}

    def _free_table(self, g: _Grid, p: PdfPage, page: _Page, segs: list) -> dict:
        """A borderless table: a TABLE over the LINEs already laid out as running text (its layout blocks are
        LAYOUT_TEXT in real output, not LAYOUT_TABLE)."""
        lines = [s.out for s in segs if s.out is not None and _inside(s, g.box)]
        cells = []
        for r0, r1, c0, c1 in g.regions:
            x, y = g.xs[c0], g.ys[r0]
            w_, h_ = g.xs[c1] - x, g.ys[r1] - y
            cell = _CellOut(x, y, w_, h_, r0, r1 - r0, False, None)
            for ln in lines:
                for wd in ln.words:
                    if x <= wd.x + wd.w / 2 <= x + w_ and y <= wd.y + wd.h / 2 <= y + h_:
                        cell.words.append(wd)
            cell.bold = False
            for cb in p.checkboxes:
                if x <= (cb.x0 + cb.x1) / 2 <= x + w_ and y <= (cb.top + cb.bottom) / 2 <= y + h_:
                    cell.sels.append(self._selection(cb))
                    self.cb_used.add(id(cb))
            cells.append(cell)
        to = _TableOut(TableInfo(), cells, list(g.ys), True, True, lines)
        to.free = True
        page.tables.append(to)
        inside = [s for s in segs if _inside(s, g.box)]
        form = any(BLANK.search(s.text) or any((m[2] - m[0]) > 20 for m in s.marks) for s in inside)
        ncols = len(g.xs) - 1
        labels = [s for s in inside if ncols % 2 == 0 and
                  max((i for i in range(ncols) if s.x0 >= g.xs[i] - 1.0), default=0) % 2 == 0]
        label_like = sum(s.text.rstrip().endswith(":") or s.bold for s in labels)
        kind = "form" if form else "kv" if labels and label_like >= 0.6 * len(labels) else "data"
        party = form and _party_row(cells)
        for c in cells:
            texts = [w for w in c.words]
            c.bold = (not form or party) and bool(texts) and \
                all(any(s.bold for s in inside if _inside_word(w, s)) for w in texts)
        return {"grid": g, "out": to, "lines": lines, "form": form, "page": page, "box": g.box, "cells": cells,
                "ruled": False, "kind": kind}

    @staticmethod
    def _selection(cb) -> _SelOut:
        if cb.base is not None and cb.size:
            _, bearing, top, bw, bh, _, _ = _checkbox(_Font(cb.size, cb.font))
            return _SelOut(cb.x0 + bearing * cb.size, cb.base - top * cb.size, bw * cb.size, bh * cb.size, cb.checked)
        return _SelOut(cb.x0, cb.top, cb.x1 - cb.x0, cb.bottom - cb.top, cb.checked)

    # paragraphs -------------------------------------------------------------------------------
    @staticmethod
    def _units(segs: list, free: list) -> list:
        """What paragraphs are built from: one LINE each, except in a borderless table, where a label LINE and the
        value LINE beside it (column pairs 1-2, 3-4, ... of a table with an even number of columns) are one unit;
        real Textract stacks such pairs row after row into one LAYOUT_TEXT ("Patient Name: Marcus Vance Date of
        Birth: ...")."""
        loc = {}
        for gi, g in enumerate(free):
            pairs = (len(g.xs) - 1) % 2 == 0
            for s in segs:
                if _inside(s, g.box):
                    cy = (s.top + s.bottom) / 2
                    r = next((i for i in range(len(g.ys) - 1) if cy < g.ys[i + 1]), len(g.ys) - 2)
                    c = max(0, max((i for i in range(len(g.xs) - 1) if s.x0 >= g.xs[i] - 1.0), default=0))
                    loc[id(s)] = (gi, r, c // 2 if pairs else c)
        units, used = [], set()
        for s in sorted(segs, key=lambda s: (s.base, s.x0)):
            if id(s) in used:
                continue
            if id(s) in loc:
                gi, r, k = loc[id(s)]
                mates = sorted((t for t in segs if loc.get(id(t)) == (gi, r, k) and id(t) not in used),
                               key=lambda t: t.x0)
                used.update(id(t) for t in mates)
                units.append(_Unit(mates, (gi, k), r))
            else:
                used.add(id(s))
                units.append(_Unit([s]))
        return units

    def _paragraphs(self, units: list, gutters: list = ()) -> list:
        """(LINEs, in a borderless table) per paragraph: LINEs in the same column with a normal line pitch and the
        same font; a list item's wrapped lines start where its text starts; table pairs stack row after row. A line
        continues the one above only if its first word would not have fitted at the end of that line."""
        flat = [s for u in units for s in u.segs]

        def limit(last: _Seg) -> float:
            """Where the column of a line ends at the latest: text beside it or on a row next to it, or a gutter."""
            beside = [o.x0 for o in flat if o.x0 > last.x1 and o.top < last.bottom + 1.7 * last.size
                      and o.bottom > last.top - 1.7 * last.size]
            return min(beside + [b for a, b, top, end in gutters if last.x1 <= b and a > last.x0 and top <= last.base <= end + 1],
                       default=float("inf"))

        def right_edge(x0: float, end: float) -> float:
            return max((s.x1 for s in flat if abs(s.x0 - x0) <= 3.0 and s.x1 <= end), default=0.0)

        def wrapped(last: _Seg, s: _Seg, start: float) -> bool:
            first, end = s.words[0], limit(last)
            room = max(right_edge(last.x0, end), right_edge(start, end)) - last.x1
            return room < 0.25 * first.size + (first.x1 - first.x0) + 1.0

        paras: list = []
        for u in sorted(units, key=lambda u: (u.base, u.x0)):
            best = None
            for para in paras:
                last = para[-1]
                pitch = u.base - last.base
                if not (0 < pitch <= 1.62 * max(u.size, last.size)):
                    continue
                if u.key is not None or last.key is not None:
                    if u.key == last.key and u.row == last.row + 1 and (best is None or last.base > best[-1].base):
                        best = para
                    continue
                s, ls = u.segs[0], last.segs[0]
                if abs(s.size - ls.size) > max(0.6, 0.085 * ls.size) or s.bold != ls.bold or s.bullet or _numbered(s):
                    continue
                if min(s.x1, ls.x1) - max(s.x0, ls.x0) <= 0:
                    continue
                head = para[0].segs[0]
                start = _text_start(head)
                # a line under the text of a list item, to the right of its bullet or number, belongs to the item
                hanging = start - head.x0 >= 0.5 * head.size and abs(s.x0 - start) <= 2.5
                # after a full stop a line under the bullet itself, not under the item's text, is a new paragraph
                if head.bullet and not hanging and start - s.x0 >= 0.5 * head.size and ls.text.rstrip().endswith("."):
                    continue
                # tightly stacked short lines (an address block: no paragraph spacing, no full stop) are one block
                stacked = abs(s.x0 - ls.x0) <= 1.0 and pitch <= 1.3 * max(u.size, last.size) \
                    and not ls.text.rstrip().endswith((".", ":")) and not _form_line(s) and not _form_line(ls)
                # a sentence that goes on in lower case, however uneven the line ends are
                goes_on = s.text[:1].islower() and ls.text[-1:].isalnum() and abs(s.x0 - ls.x0) <= 1.0 \
                    and len(ls.words) >= 4 and s.x0 < min([b for _, b, t, e in gutters if ls.x0 < b and t <= ls.base <= e + 1],
                                                         default=float("inf"))
                if (abs(s.x0 - ls.x0) <= 3.0 or abs(s.x0 - start) <= 3.0) and \
                        (hanging or stacked or goes_on or wrapped(last.segs[-1], s, start)):
                    if best is None or last.base > best[-1].base:
                        best = para
            if best is not None:
                best.append(u)
            else:
                paras.append([u])
        return [([s for u in para for s in u.segs], para[0].key is not None) for para in paras]

    def _beside(self, segs: list, gutters: list) -> set:
        """LINEs of text size with another LINE on their row in the same text column: a bold value beside its label, or
        a label beside its value, is no heading."""
        out = set()
        flat = [(s, s.bold, s.top, s.bottom, s.x0, s.x1) for s in segs]
        for a, bold, top, bottom, x0, x1 in flat:
            if not bold or a.size >= 1.15 * self.body_size:
                continue
            for _, other, t, b, c, d in flat:
                if not other and min(bottom, b) - max(top, t) > 0.5 * min(bottom - top, b - t) and not any(
                        min(x1, d) <= (g0 + g1) / 2 <= max(x0, c) and u <= a.base <= e + 1 for g0, g1, u, e in gutters):
                    out.add(id(a))
                    break
        return out

    def _para_recs(self, para: list, p: PdfPage, in_table: bool = False) -> list:
        text = " ".join(s.text for s in para).strip()
        lines = [s.out for s in para]
        first = para[0]
        if in_table:
            return [_Rec("TEXT", lines)]
        if first.bullet:
            return [_Rec("LIST_ITEM", lines)]
        words = text.split()
        big = first.size >= 1.15 * self.body_size
        # bold means every word with a letter or digit is bold: a bold "Label:" before a plain value is not a heading
        bold = all(w.bold for s in para for w in s.words if any(ch.isalnum() for ch in w.text))
        # a display-size title may wrap: two or three lines in one size (real output: one LAYOUT_TITLE)
        wrapped = (2 <= len(para) <= 3 and len(words) <= 20 and first.size >= 1.3 * self.body_size
                   and all(abs(s.size - first.size) <= 0.6 for s in para))
        # a bold section heading a little larger than the text may wrap in a narrow column (two or three lines)
        wrapped = wrapped or (2 <= len(para) <= 3 and len(words) <= 12 and bold and first.size >= 1.08 * self.body_size
                              and all(abs(s.size - first.size) <= 0.6 for s in para))
        # a "Label: value" line is text even when all of it is bold (real output 4 of 4), but a numbered label starts
        # a heading ("Section 2: Employment Classification", 3 of 3)
        m = LABEL.match(text)
        larger = bold and first.size >= 1.08 * self.body_size       # "Spotlight: Canary Rollbacks", set as a heading
        label_value = not big and not larger and bool(m) and bool(text.split(":", 1)[1].strip()) and \
            not re.search(r"\b(\d+(\.\d+)*|[IVXLC]+|[A-Z])$", m.group(1))
        # a large figure ("656,400 km", "$1.2M", "12 vehicles") is a value, not a heading
        figure = bool(re.match(r"[\d$\u20ac\u00a3+-]", text)) and len(words) <= 3 and \
            not any(t[:1].isupper() and t[1:2].islower() for t in words[1:])    # "1 Scope" is a numbered heading
        # a bold line inside a drawn box (a label, a card) is the box's text, not a section heading
        framed = not big and any(_inside(first.words[0], f.box) for f in getattr(self, "frames", []))
        if not framed and (len(para) == 1 and 0 < len(words) <= 12 or wrapped) and text[-1:] not in ".:;," \
                and (bold or big) \
                and not CAPTION.match(text) and not _form_line(first) and not label_value and not figure \
                and not (id(first) in self.beside and not _numbered(first)) \
                and not (not big and any(0 <= x - first.x1 <= 0.25 * p.width and (y - 3 <= (first.top + first.bottom) / 2 <= y + h + 3 if box
                                                                                  else -1 <= y + h - first.base <= 6) for x, y, _, h, box in self.spaces)):
            # a numbered heading ("1. Executive Summary") is a section header, not a list item (4 of 4)
            if p.idx == 0 and not self.title_used and not self._body_seen:
                # the name of a company over its paper: the title, set larger, comes below it
                if first.top <= 0.14 * p.height and any(w.size >= first.size + 1.0 for w in p.words if first.bottom < w.top <= 0.45 * p.height):
                    return [_Rec("HEADER", lines)]
                self.title_used = True
                return [_Rec("TITLE", lines)]
            return [_Rec("SECTION_HEADER", lines)]
        if _numbered(first):
            return [_Rec("LIST_ITEM", lines)]
        if p.idx == 0:
            self._body_seen = True
        rec = _Rec("TEXT", lines)
        rec.form = len(para) == 1 and _form_line(first)
        rec.blank = bool(BLANK.search(text)) or any(m for s in para for m in s.marks if (m[2] - m[0]) > 20)
        return [rec]

    _body_seen = False
    beside: set = set()
    spaces: list = []

    def _table_recs(self, t: dict) -> list:
        if not t["form"]:
            box = t["box"]
            return [_Rec("TABLE", t["lines"], (box[0], box[1], box[2] - box[0], box[3] - box[1]))]
        # a signature table: party names as section headers, the rest one key/value block (as real Textract)
        recs = []
        for c in sorted(t["cells"], key=lambda c: (c.row, c.x)):
            ls = [ln for ln in t["lines"] if ln.words and ln.words[0] in c.words]
            if not ls:
                continue
            text = " ".join(w.text for ln in ls for w in ln.words)
            # party names head a ruled signature table (contract: 2 of 2); in a borderless one they stay in the block
            bold = c.bold and t["ruled"] and len(text.split()) <= 12 and text[-1:] not in ".:;,"
            recs.append(_Rec("SECTION_HEADER" if bold else "KEY_VALUE", ls))
        return recs

    def _mark_form_runs(self, recs: list):
        """Stacked "Label: value" lines form one block: LAYOUT_KEY_VALUE when the run holds a "____" blank, else
        one LAYOUT_TEXT (the .docx rule, from real Textract output)."""
        i = 0
        while i < len(recs):
            blank_text = recs[i].kind == "TEXT" and getattr(recs[i], "blank", False)
            if not getattr(recs[i], "form", False) and not blank_text:
                i += 1
                continue
            # real output groups stacked label lines in Word's PDFs even with space between them, but keeps them apart
            # in Pages and PyMuPDF PDFs; grouping tight lines only raised layout agreement on 100 PDFs (90.2 vs 89.9%)
            # but lowered it on every Word set (fixtures 94.3 -> 93.5%), so Word's behaviour is kept
            j = i
            while j < len(recs) and recs[j].kind == "TEXT" and (getattr(recs[j], "form", False)
                                                               or getattr(recs[j], "blank", False)):
                j += 1
            run = recs[i:j]
            blank = any(getattr(r, "blank", False) for r in run)
            if len(run) >= 2 or blank:
                gid = next(self.group_ids)
                for r in run:
                    r.group = gid
                    if blank:
                        r.kind = "KEY_VALUE"
            i = max(j, i + 1)

    def _titles_and_footers(self, paras: list, head: list, tables: list, page: _Page):
        """TABLE_TITLE as in real output on these PDFs: the section heading above the table together with the
        paragraph between them (an intro sentence or a "Table N" caption); a lone heading or caption directly above;
        none under the document's title; for a table at the top of a page, the page header just above it.
        TABLE_FOOTER: a "Source:" / "Note:" paragraph directly below."""
        for t in tables:
            x0, top, x1, bottom = t["box"]
            near = lambda pa: min(pa[-1].x1, x1) > max(pa[0].x0, x0) or min(s.x1 for s in pa) > x0
            above = sorted([(pa, k) for pa, k in paras if pa[-1].bottom <= top + 2 and near(pa)],
                           key=lambda pk: -pk[0][-1].bottom)
            title = None
            if above:
                p1, k1 = above[0]
                gap1 = top - p1[-1].bottom
                p2, k2 = above[1] if len(above) > 1 else (None, None)
                if gap1 <= 4.0 * p1[-1].size:
                    if k1 == "TITLE":
                        title = None
                    elif k1 == "SECTION_HEADER":
                        title = p1
                    elif p2 is not None and k2 == "SECTION_HEADER" and p1[0].top - p2[-1].bottom <= 4.0 * p1[0].size \
                            and len(p1) <= 4:
                        title = p2 + p1
                    elif CAPTION.match(p1[0].text):
                        title = p1
            if title is None and not above and top <= 0.2 * page.ph and head:
                lines = [s for pa, _ in head for s in pa if s.bottom <= top + 2 and top - s.bottom <= 60]
                if lines:
                    title = lines
            placed = t["out"].info.title_placed or []
            if title is not None and not any(pg is page for pg, _ in placed):
                t["out"].info.title_placed = placed + [(page, [s.out for s in title])]
            # TABLE_FOOTER: a "Source:" / "Note:" paragraph directly below. Real output also takes other paragraphs
            # close under a table (a "Label: ..." one within 25 pt: 15 of 20) but not consistently; widening the rule
            # did not raise agreement on 80 PDFs (90.5 -> 90.5 / 89.9%), so it stays narrow
            below = sorted([pa for pa, _ in paras if pa[0].top >= bottom - 2], key=lambda pa: pa[0].top)
            if below and below[0][0].top - bottom <= 3.0 * below[0][0].size and NOTE.match(below[0][0].text):
                t["out"].info.footer_placed = [(page, [s.out for s in below[0]])]

    @staticmethod
    def _reading_order(items: list, p: PdfPage) -> list:
        """Layout blocks in reading order: top to bottom; side-by-side blocks in a band of columns are read column by
        column (left column first), as real Textract orders layout blocks."""
        def box(kind, it):
            if kind == "p":
                segs = it[0]
                return min(s.x0 for s in segs), min(s.top for s in segs), max(s.x1 for s in segs), \
                    max(s.bottom for s in segs)
            if kind == "t":
                return it["box"]
            return it
        boxed = sorted(((box(k, it), k, it) for k, it in items), key=lambda b: (b[0][1], b[0][0]))
        out, band = [], []
        width = max(1.0, max((b[0][2] for b in boxed), default=1.0) - min((b[0][0] for b in boxed), default=0.0))

        def flush():
            if not band:
                return
            mid = p.width / 2
            left = [b for b in band if b[0][2] <= mid + 12]
            right = [b for b in band if b not in left]
            if left and right and all(r[0][0] >= mid - 12 for r in right):
                out.extend(sorted(left, key=lambda b: b[0][1]) + sorted(right, key=lambda b: b[0][1]))
            else:
                out.extend(sorted(band, key=lambda b: (b[0][1], b[0][0])))
            band.clear()

        for b in boxed:
            full = (b[0][2] - b[0][0]) >= 0.55 * width
            if full:
                flush()
                out.append(b)
            else:
                band.append(b)
        flush()
        return [(k, it) for _, k, it in out]


def _party_row(cells: list) -> bool:
    """The first row of a signature table names the parties by company name ("Owner (Apex Heavy Rentals LLC)")."""
    first = [" ".join(w.text for w in c.words) for c in cells if c.row == 0 and c.words]
    return bool(first) and all(PARTY.search(t) and ":" not in t for t in first)


def _cell_key(c: _CellOut) -> str:
    return " ".join(w.text for w in c.words)


def _numbered(s: _Seg) -> bool:
    if len(s.words) < 2:
        return False
    a, b = s.words[0], s.words[1]
    if re.fullmatch(r"\d+(\.\d+)+", a.text) and b.text[:1].islower():
        return False                    # "... as set out in section" / "6.2 of the agreement": a reference, not a label
    return bool(NUM_LABEL.match(a.text)) and b.x0 - a.x1 >= 1.5     # a tab (Word) or a space (Chrome)


def _text_start(s: _Seg) -> float:
    """Where a list item's text starts (after its label), for its wrapped lines."""
    if s.bullet:
        return s.words[0].x0
    if _numbered(s):
        return s.words[1].x0
    return s.x0


def _form_line(s: _Seg) -> bool:
    """A "Label: value" line with a bold label of at most three words and a plain value, or a "____" blank."""
    text = s.text
    if BLANK.search(text) or any((m[2] - m[0]) > 20 for m in s.marks):
        return True
    m = LABEL.match(text)
    if not m or len(m.group(1).split()) > 3:
        return False
    n = len(m.group(0).split())
    label, value = s.words[:n], s.words[n:]
    return bool(label) and all(w.bold for w in label) and bool(value) and not all(w.bold for w in value)


def ocr_lines(resp: dict, box: tuple) -> list:
    """LINEs of a Textract response for a picture, placed into the picture's box on the page (x0, top, x1, bottom)."""
    by_id = {b["Id"]: b for b in resp.get("Blocks", [])}
    x0, top, x1, bottom = box
    w, h = x1 - x0, bottom - top
    outs = []
    for b in resp.get("Blocks", []):
        if b.get("BlockType") != "LINE":
            continue
        words = []
        for rel in b.get("Relationships") or []:
            if rel.get("Type") != "CHILD":
                continue
            for wid in rel["Ids"]:
                wb = by_id.get(wid)
                if wb and wb.get("BlockType") == "WORD":
                    bb = wb["Geometry"]["BoundingBox"]
                    words.append(_WordOut(wb.get("Text", ""), x0 + bb["Left"] * w, top + bb["Top"] * h,
                                          bb["Width"] * w, bb["Height"] * h))
        if words:
            outs.append(_LineOut(words))
    return outs


__all__ = ["_PdfLayout", "ocr_lines"]
