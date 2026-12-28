"""Form fields (FeatureTypes FORMS): which printed label goes with which value.

Works on the format-neutral page model, so every format simulator gets the same fields. The rules follow what real
Textract returned for 39 form pages (benchmarks/forms/seed, 426 key/value pairs); the count after each rule is the
number of real pairs of that kind:

  label ending in ":" with its value on the same row, in the same cell or in the next cell   232 (42 with no value)
  checkbox with its label: the label is the KEY, the SELECTION_ELEMENT the VALUE                87
  two-cell table rows without a colon ("Subtotal" | "$12,450.00"; a two-column label grid)      63
  "Page" -> "1 of 2"                                                                             6 of 6 such lines

Real Textract also pairs some headings with the paragraph below them (13) and makes pairs no rule predicts (about 30,
most with a low Confidence); those are not simulated.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_MAX_KEY_WORDS = 6
_MONEY = re.compile(r"^[($\-+€£]*\d[\d,]*(\.\d+)?\)?%?$")
_PAGE_OF = re.compile(r"^\d+ of \d+$")


@dataclass
class Field:
    key: list                                   # WORD objects of the label
    value: list = field(default_factory=list)   # WORD objects of the value (may be empty)
    sels: list = field(default_factory=list)    # SELECTION_ELEMENT objects of the value (a checkbox field)
    blank: tuple = None                         # box of an empty value: the space to fill in right of the label
    key_sels: list = field(default_factory=list)  # a checkbox that is part of the KEY (a box before a sentence)


def _box(words) -> tuple:
    x0 = min(w.x for w in words)
    y0 = min(w.y for w in words)
    return x0, y0, max(w.x + w.w for w in words), max(w.y + w.h for w in words)


def _same_row(a: tuple, b: tuple) -> bool:
    """Vertical centres within half the smaller height."""
    return abs((a[1] + a[3]) / 2 - (b[1] + b[3]) / 2) <= 0.5 * min(a[3] - a[1], b[3] - b[1])


def _label_end(words: list):
    """Index of the word that ends a leading label ("Start Date:"), or None."""
    for i, w in enumerate(words[:_MAX_KEY_WORDS]):
        t = w.text
        if len(t) > 1 and t.endswith(":") and not t[:-1].replace(".", "").isdigit():
            # a label starts with a capital or a digit; "settlement without delay:" is the end of a sentence
            return i if not words[0].text[:1].islower() or any(ch.isupper() for ch in words[0].text) else None
    return None


def _continued(line, value: list, lines: list, cell_of: dict, used: set) -> list:
    """Words of the lines a value runs on to. Real output keeps a wrapped value whole ("Worksite Delivery Address:" with
    a second line, 2 of 2): the next lines start at the label's or the value's left edge, follow at line distance,
    and are no label themselves."""
    out, cur = [], line
    lefts = (_box(line.words)[0], _box(value)[0])
    full = _box(line.words)[2]
    while True:
        cb = _box(cur.words)
        nxt = [o for o in lines if o is not cur and id(o.words[0]) not in cell_of and id(o.words[0]) not in used
               and min(abs(_box(o.words)[0] - x) for x in lefts) <= 2
               and 0 < _box(o.words)[1] - cb[1] <= 1.7 * (cb[3] - cb[1]) and _label_end(o.words) is None]
        # a wrapped line follows a full one: the line above reaches about as far right as any line of the value
        if len(nxt) != 1 or cb[2] < full - 0.35 * (full - lefts[0]):
            return out
        cur = nxt[0]
        full = max(full, _box(cur.words)[2])
        out += cur.words


def _blank(key: list, lines: list, cell_of: dict, pg) -> tuple:
    """Box of an empty value. Real output (42 empty values): it starts about 2.4 pt right of the label, at the label's
    height, and covers the space to fill in: here the "____" run on the row, else the rest of the cell, else 100 pt."""
    kb = _box(key)
    x0 = kb[2] + 2.4
    marks = [m for l in lines for m in l.marks
             if m[0] >= kb[2] - 1 and kb[1] - 2 <= m[1] + m[3] / 2 <= kb[3] + 4]
    home = cell_of.get(id(key[0]))
    if marks:
        first = min(marks, key=lambda m: m[0])
        x1 = first[0] + first[2]
    elif home is not None:
        x1 = home[1].x + home[1].w - 3
    else:
        x1 = min(x0 + 100, pg.pw - 36)
    return (x0, kb[1], max(x1 - x0, 6.0), kb[3] - kb[1])


def _unmarked(pg, lines: list, cell_of: dict, used: set, headings: set) -> list:
    """Labels without a colon: with a box or a drawn line to write in beside them, or with a value set in another style
    ("Asset number" in grey, "HX-0207" in bold) when two or more such pairs stand under each other."""
    data = {i for i, t in enumerate(pg.tables) if not getattr(t, "free", False) or getattr(t, "head_rows", None) or any(c.header for c in t.cells)}
    ok = lambda l: id(l) not in headings and not any(id(w) in used for w in l.words) and not any(cell_of.get(id(w), (None,))[0] in data for w in l.words)
    every = [(l, _box(l.words)) for l in lines]
    hard = {i for i, t in enumerate(pg.tables) if not getattr(t, "free", False)}
    lone = lambda l: id(l) not in headings and not any(id(w) in used or cell_of.get(id(w), (None,))[0] in hard for w in l.words)
    some = [(l, b) for l, b in every if ok(l) or lone(l) and any(0 <= s[0] - b[2] + 2 <= 0.25 * pg.pw and s[1] - 3 <= (b[1] + b[3]) / 2 <= s[1] + s[3] + 3
                                                                for s in pg.spaces)]
    text = lambda l: " ".join(w.text for w in l.words)
    named = lambda l: len(l.words) <= 6 and (text(l)[:1].isupper() or text(l)[:1].isdigit() and "-" in text(l).split()[0]) and (text(l)[-1:] not in ".;,!" or
                                                                               text(l).split()[-1].lower() in ("no.", "nos.", "ref.", "ext.", "tel.", "nr.", "etc.")) and not _MONEY.match(text(l).replace(" ", "")) \
        and any(ch.isalpha() for ch in text(l).split()[0])
    out, loose = [], []
    taken: set = set()
    turns: dict = {}
    for l, _ in some:                           # "Phone 555-0176" in one line: the label ends where the style changes
        t = getattr(l, "turn", 0)
        head = " ".join(w.text for w in l.words[:t])
        if t and t <= 6 and head[:1].isupper() and head[-1:] not in ".:;,!" and not any(ch.isdigit() for ch in head.split()[0]):
            turns[id(l)] = (l, t)
    for l, t in turns.values():
        key, value = list(l.words[:t]), list(l.words[t:])
        kb, vb = _box(key), _box(value)
        ruled = any(not s[4] and s[0] - 6 <= vb[0] and vb[2] <= s[0] + s[2] + 6 and -4 <= s[1] + s[3] - vb[3] <= 8 and s[0] >= kb[0] + 0.4 * (kb[2] - kb[0])
                    for s in pg.spaces)
        if ruled:
            out.append(Field(key, value))
            taken.add(id(l))
    for l, b in some:
        if id(l) in taken or not named(l) or l.style is None:
            continue
        mid = (b[1] + b[3]) / 2
        after = sorted(((o, c) for o, c in every if o is not l and c[0] > b[2] - 1 and _same_row(b, c)), key=lambda q: q[1][0])
        nxt = after[0] if after else None
        space = min((s for s in pg.spaces if s[0] >= b[2] - 2 and s[0] - b[2] <= 0.25 * pg.pw and s[1] - 3 <= mid <= s[1] + s[3] + 3
                     and (nxt is None or nxt[1][0] >= s[0] - 1)), key=lambda s: s[0], default=None)
        if space:
            x, y, w, h, boxed = space
            inside = [o for o, c in some if o is not l and x - 1 <= c[0] and c[2] <= x + w + 1 and y - 2 <= (c[1] + c[3]) / 2 <= y + h + 1]
            out.append(Field(list(l.words), [q for o in inside for q in o.words], blank=(x, b[1], w, b[3] - b[1])))
            taken |= {id(o) for o in [l, *inside]}
        elif nxt and ok(nxt[0]) and nxt[0].style and nxt[0].style != l.style and nxt[1][0] - b[2] <= 0.3 * pg.pw:
            loose.append((l, b, *nxt))
    for l, b, v, c in sorted(loose, key=lambda q: (round(q[1][1] / 4), q[1][0])):
        if id(l) in taken or id(v) in taken:
            continue
        like = [q for q in loose if q[0].style == l.style and q[2].style == v.style and abs(q[1][0] - b[0]) <= 2
                and (abs(q[3][0] - c[0]) <= 2 or abs(q[3][2] - c[2]) <= 2)]
        across = [q for q in loose if q[0].style == l.style and q[2].style == v.style and q[0] is not l and _same_row(q[1], b)]
        if len(like) < 2 or len(like) + len(across) < 3:
            continue
        value, last = list(v.words), c
        for o, d in sorted(some, key=lambda q: q[1][1]):        # the lines a value runs on to
            if 0 < d[1] - last[1] <= 1.7 * (last[3] - last[1]) and (abs(d[0] - c[0]) <= 2 or abs(d[2] - c[2]) <= 2) and o.style == v.style \
                    and not any(_same_row(e, d) and abs(e[0] - b[0]) <= 2 for q, e in every if q is not o):
                value, last = value + list(o.words), d
        out.append(Field(list(l.words), value))
        taken |= {id(l), id(v)}
    return out


def fields(pg) -> list:
    """The form fields of one page, in reading order."""
    lines = [l for z in ("head", "body", "foot") for l in pg.lines[z] if l.words]
    cell_of: dict = {}
    for ti, t in enumerate(pg.tables):
        for c in t.cells:
            for w in c.words:
                cell_of[id(w)] = (ti, c)
    used: set = set()
    out: list = []

    def take(f: Field):
        used.update(id(w) for w in f.key + f.value)
        out.append(f)

    def free(words) -> bool:
        return not any(id(w) in used for w in words)

    # ---- checkboxes with the label right of the box (outside tables, or box and label in one cell)
    ncols_of: dict = {}
    box_cell: dict = {}
    for t in pg.tables:
        rows: dict = {}
        for c in t.cells:
            rows.setdefault(c.row, []).append(c)
            for s in c.sels:
                box_cell[id(s)] = c
        ncols_of[id(t)] = max((len(r) for r in rows.values()), default=0)
    sb_of = lambda s: (s.x, s.y, s.x + s.w, s.y + s.h)
    every = sorted([s for t in pg.tables for c in t.cells for s in c.sels] + list(getattr(pg, "sels", [])),
                   key=lambda s: (round(s.y), s.x))
    labelled: set = set()
    for s in every:
        home = box_cell.get(id(s))
        if home is not None and not home.words:
            continue                               # a cell that holds only the box: see below
        sb = sb_of(s)
        stop = min((o.x for o in every if o is not s and o.x > s.x and _same_row(sb, sb_of(o))), default=float("inf"))
        pool = [l.words for l in lines] if home is None else [home.words]
        best = None
        for words in pool:
            ws = [w for w in words if s.x + s.w - 1 <= w.x < stop and _same_row(sb, (w.x, w.y, w.x + w.w, w.y + w.h))]
            if ws and ws[0].x - (s.x + s.w) <= 3 * s.w and (best is None or ws[0].x < best[0].x):
                best = ws
        if home is not None and best is None:       # the box and its word fell into two cells of an unruled table
            beside = [w for l in lines for w in l.words if s.x + s.w - 1 <= w.x < stop and _same_row(sb, (w.x, w.y, w.x + w.w, w.y + w.h))]
            if beside and min(w.x for w in beside) - (s.x + s.w) <= 3 * s.w:
                best = sorted(beside, key=lambda w: w.x)
        if not best or not free(best):
            continue
        if home is None:
            # the sentence after a box may run on below, starting under its first word
            # (or under the box itself, as a browser wraps a label); a line with a box of its own is another label
            cur = best
            while True:
                cb = _box(cur)
                nxt = [l.words for l in lines if free(l.words) and l.words[0] is not cur[0]
                       and min(abs(l.words[0].x - best[0].x), abs(l.words[0].x - s.x)) <= 2
                       and 0 < _box(l.words)[1] - cb[1] <= 1.7 * (cb[3] - cb[1])
                       and id(l.words[0]) not in cell_of and _label_end(l.words) is None
                       and not any(o is not s and 0 <= l.words[0].x - (o.x + o.w) <= 3 * o.w
                                   and _same_row(sb_of(o), _box(l.words)) for o in every)]
                if len(nxt) != 1 or len(cur) < 4:
                    break
                cur = nxt[0]
                best = best + cur
        labelled.add(id(s))
        take(Field(best, [], [s]))

    # ---- cells that hold only a box
    for t in pg.tables:
        rows = {}
        for c in t.cells:
            rows.setdefault(c.row, []).append(c)
        # fields in tables of two or three columns (real: 59 of 59 boxes), not in wider ones (0 of 42). The label is
        # the text cell next to the box, right before left; two boxes in a row (Yes | No) are one value
        if ncols_of[id(t)] > 3:
            continue
        for cells in rows.values():
            cells.sort(key=lambda c: c.x)
            boxes = [o for o in cells if o.sels and not o.words]
            if not boxes:
                continue
            # the label: the row's first text cell (the item a "Selected" column belongs to); real output is not
            # consistent here (the next cell in one document, the first cell plus the cells between in another, no
            # field in a third), so the simulator follows the document
            texts = [o for o in cells if o.words and not o.sels]
            label = next((o for o in texts if o.x < boxes[0].x), None) or (texts[0] if texts else None)
            if label is not None and free(label.words):
                take(Field(list(label.words), [], [s for o in boxes for s in o.sels]))

    # ---- "Label:" with the value on the same row
    def neighbour(key_words: list):
        """The LINE right of a label on its row: in the same cell, in the next cell of the row, or both outside
        tables."""
        kb = _box(key_words)
        home = cell_of.get(id(key_words[0]))
        best = None
        for l in lines:
            if not free(l.words) or l.words[0] is key_words[0]:
                continue
            lb = _box(l.words)
            if lb[0] < kb[2] - 1 or not _same_row(kb, lb) or lb[0] - kb[2] > 0.5 * pg.pw:
                continue
            there = cell_of.get(id(l.words[0]))
            if (home is None) != (there is None):
                continue
            if home is not None and there[1] is not home[1] and (there[0] != home[0] or there[1].row != home[1].row):
                continue
            if best is None or lb[0] < _box(best.words)[0]:
                best = l
        return best

    # a heading with a colon ("Section A: Policyholder Details") names a part of the form, not a field
    headings = {id(l) for r in pg.recs["body"] if r.kind in ("TITLE", "SECTION_HEADER") for l in r.lines}
    for l in lines:
        if id(l) in headings:
            continue
        ws = [w for w in l.words if id(w) not in used]
        if len(ws) != len(l.words):
            continue
        i = _label_end(ws)
        if i is None:
            if len(ws) >= 4 and ws[0].text == "Page" and _PAGE_OF.match(" ".join(w.text for w in ws[1:])):
                take(Field(ws[:1], ws[1:]))
            continue
        key, value = ws[:i + 1], ws[i + 1:]
        home = cell_of.get(id(key[0]))
        j = _label_end(value)
        if j is not None:            # "City: Bellevue State: WA": the first value ends where the next label starts
            value = value[:max(0, j - (_MAX_KEY_WORDS - 1))] if j >= _MAX_KEY_WORDS else []
        if not value:
            n = neighbour(key)
            if n is not None and _label_end(n.words) is None:
                value = list(n.words)
        if value and home is None:
            value = value + _continued(l, value, lines, cell_of, used)
        f = Field(key, value)
        if not value:
            f.blank = _blank(key, lines, cell_of, pg)
        take(f)

    for f in _unmarked(pg, lines, cell_of, used, headings):
        if free(f.key + f.value):
            take(f)

    # ---- table rows of a label cell and a value cell, without a colon
    for t in pg.tables:
        rows = {}
        for c in t.cells:
            rows.setdefault(c.row, []).append(c)
        ncols = max((len(r) for r in rows.values()), default=0)
        # a label grid: label | value | label | value in every row, the labels bold and the values not
        lab = [c for r in rows.values() for c in sorted(r, key=lambda c: c.x)[0::2] if c.words]
        val = [c for r in rows.values() for c in sorted(r, key=lambda c: c.x)[1::2] if c.words]
        grid = ncols in (2, 4, 6) and all(len(r) == ncols for r in rows.values()) and bool(lab) and bool(val) \
            and not any(c.sels for c in t.cells) and any(
                sum(m(c) for c in lab) >= 0.8 * len(lab) and sum(m(c) for c in val) <= 0.1 * len(val)
                for m in (lambda c: c.bold, lambda c: c.shaded))
        heads = getattr(t, "head_rows", set())
        pairs = [r for k, r in rows.items() if k not in heads and len([c for c in r if c.words]) == 2
                 and not any(c.sels for c in r)]
        # a two-column table is a label grid when most rows hold a label and a value (a signature table has rows of
        # blank lines and one row of captions: not a grid)
        label_table = ncols == 2 and len(pairs) >= 2 and len(pairs) >= 0.6 * len(rows)
        for ri, cells in rows.items():
            cells.sort(key=lambda c: c.x)
            full = [c for c in cells if c.words]
            if label_table and len(full) == 1 and full[0] is cells[0] and len(cells) == 2 and ri not in heads \
                    and not cells[1].sels and free(full[0].words) and len(full[0].words) <= _MAX_KEY_WORDS:
                # a label whose value cell is empty ("Preferred Name" | ""): a field without a value
                v = cells[1]
                kb = _box(full[0].words)
                take(Field(list(full[0].words), blank=(v.x + 3, kb[1], max(v.w - 6, 6.0), kb[3] - kb[1])))
                continue
            if len(full) < 2 or ri in heads or any(c.header for c in cells) or any(c.sels for c in cells):
                continue
            if grid and not (label_table and len(full) == 2):
                for a, b in zip(cells[0::2], cells[1::2]):
                    if a.words and b.words and free(a.words) and free(b.words):
                        take(Field(list(a.words), list(b.words)))
                continue
            a, b = full[-2], full[-1]
            if not (free(a.words) and free(b.words)) or len(a.words) > _MAX_KEY_WORDS:
                continue
            text_a = " ".join(w.text for w in a.words)
            if not any(ch.isalpha() for ch in text_a) or _MONEY.match(text_a.replace(" ", "")):
                continue
            two_col = label_table and len(full) == 2
            total = ncols >= 3 and len(full) <= 3 and len(full) < ncols and b is cells[-1] and \
                bool(_MONEY.match("".join(w.text for w in b.words)))
            if two_col or total:
                take(Field(list(a.words), list(b.words)))
    out.sort(key=lambda f: (round(min(w.y for w in f.key) / 4), min(w.x for w in f.key)))
    return out
