"""Tables marked by horizontal rules only: a stack of lines with the same two ends. The ends are the table's sides, so text of
a neighbouring page column stays out; between two rules stands one row, wrapped or not, or several rows."""
from __future__ import annotations

import collections
import statistics


def _stacks(rules: list, fills: list) -> list:
    """Rules (y, x0, x1) with the same ends, top to bottom; a shaded band of that width counts with its two edges."""
    groups: list = []
    for y, a, b in sorted(rules, key=lambda r: r[0]):
        g = next((g for g in groups if abs(g[0][1] - a) <= 3.0 and abs(g[0][2] - b) <= 3.0), None)
        if g is None:
            groups.append([(y, a, b)])
        elif y - g[-1][0] > 3.0:
            g.append((y, a, b))
    for g in groups:
        for a, b, top, bottom in bands(fills):
            if abs(a - g[0][1]) <= 3.0 and abs(b - g[0][2]) <= 3.0:
                g += [(y, g[0][1], g[0][2]) for y in (top, bottom) if all(abs(y - o[0]) > 3.0 for o in g)]
        g.sort()
    return groups


def bands(fills: list) -> list:
    """Filled boxes side by side on one height (the cells of a shaded header) as one band: (x0, x1, top, bottom)."""
    out: list = []
    for f in sorted((f for f in fills if getattr(f, "tinted", True)), key=lambda f: (round(f.top), f.x0)):
        b = out[-1] if out else None
        if b and abs(b[2] - f.top) <= 1.0 and abs(b[3] - f.bottom) <= 1.0 and f.x0 - b[1] <= 2.5:
            b[1] = max(b[1], f.x1)
        else:
            out.append([f.x0, f.x1, f.top, f.bottom])
    return out


def _runs(row: list) -> list:
    """The pieces of a visual row: words with no wide gap between them."""
    out: list = []
    for w in row:
        if out and w.x0 - out[-1][-1].x1 <= 1.1 * w.size and not w.brk:
            out[-1].append(w)
        else:
            out.append([w])
    return out


def columns(rows: list, x0: float, x1: float) -> list:
    """Column boundaries: the empty strips through the rows that have (nearly) as many pieces as the fullest one."""
    pieces = [_runs(r) for r in rows]
    most = max(map(len, pieces), default=0)
    full = [r for r, p in zip(rows, pieces) if len(p) >= max(2, 0.6 * most) and p[0][0].x0 < x0 + 0.35 * (x1 - x0)]
    if len(full) < 2:
        return []
    size = statistics.median(w.size for r in full for w in r)
    cover: list = []
    for a, b in sorted((w.x0, w.x1) for r in full for w in r):
        if cover and a <= cover[-1][1] + 0.3:
            cover[-1][1] = max(cover[-1][1], b)
        else:
            cover.append([a, b])
    need = 0.35 * size if len(full) >= 6 else 0.55 * size
    xs = [x0] + [(a[1] + b[0]) / 2 for a, b in zip(cover, cover[1:]) if b[0] - a[1] >= need] + [x1]
    # "On hand" over right-aligned figures: the strip between its two words has nothing below it on one side, so it is no column's edge
    head = _runs(rows[0])
    below = [(w.x0 + w.x1) / 2 for r in full if r is not rows[0] for w in r]
    k = 1
    while k < len(xs) - 1:
        a, b, c = xs[k - 1], xs[k], xs[k + 1]
        if any(p[0].x0 < b < p[-1].x1 for p in head) and (not any(a <= m < b for m in below) or not any(b <= m < c for m in below)):
            del xs[k]
        else:
            k += 1
    return xs


def _records(rows: list, xs: list) -> list:
    """The visual rows between two rules as table rows: a new one begins where the last column has text again."""
    col = lambda w: max(0, min(len(xs) - 2, sum((w.x0 + w.x1) / 2 >= x for x in xs[1:-1])))
    out: list = []
    base = lambda r: max(w.base for w in r)
    step = [base(b) - base(a) for a, b in zip(rows, rows[1:])]
    # lines of one wrapped row stand closer than rows do; a list set that tight throughout has several rows of many cells
    wide = sum(len({col(w) for w in r}) >= max(2, 0.6 * (len(xs) - 1)) for r in rows)
    dense = len(rows) >= 4 and wide >= 0.75 * len(rows)
    # rows whose wrapped cells stand above and below the middle: every other line belongs to the full row next to it
    whole = [k for k, r in enumerate(rows) if 0 in {col(w) for w in r} and len({col(w) for w in r}) >= max(2, 0.5 * (len(xs) - 1))]
    if len(whole) >= 3 and len(whole) < len(rows) and all(min(abs(base(r) - base(rows[k])) for k in whole) <= 1.05 * max(w.size for w in r) for r in rows):
        parts: dict = {k: [] for k in whole}
        for r in rows:
            parts[min(whole, key=lambda k: abs(base(r) - base(rows[k])))].append(r)
        return [parts[k] for k in whole]
    for k, row in enumerate(rows):
        here = {col(w) for w in row}
        if out and not dense and step[k - 1] <= 1.35 * max(w.size for w in row):
            out[-1].append(row)
            continue
        before = {col(w) for r in out[-1] for w in r} if out else set()
        last = len(xs) - 2
        again = last in here and last in before and (len(here) >= 2 or 0 in here)
        size = max(w.size for w in row)
        far = bool(out) and min(w.top for w in row) - max(w.bottom for r in out[-1] for w in r) > 0.9 * size and 0 in here and len(here) >= 2
        if not out or again or far:
            out.append([row])
        else:
            out[-1].append(row)
    return out


def _tight(row: list, below: float, room: float = 0.0) -> bool:
    return -0.6 * max(w.size for w in row) <= below - max(w.bottom for w in row) <= max(2.2 * max(w.size for w in row), room)


def _same_columns(gaps: list, i: int, j: int, x0: float, x1: float) -> int:
    """How far the intervals i, i+1 ... share one set of columns: j, or the first whose text lies across them."""
    if j - i < 2:
        return j
    parts = [len(_runs(r)) for _, _, rows in gaps[i:j] for r in rows]
    most = max(parts)
    for k in range(i + 1, j):
        xs = columns([r for _, _, rows in gaps[i:k] for r in rows], x0, x1) if k - i > 1 else []
        both = columns([r for _, _, rows in gaps[i:k + 1] for r in rows], x0, x1)
        if xs and len(xs) >= 3 and len(both) < len(xs) and k - i >= 2:
            return k
        for r in gaps[k][2]:
            p = _runs(r)
            if len(both) >= 3 and p[0][0].x0 < both[1] and len(p) > 1 and any(
                    q[0].x0 < x - 2 and q[-1].x1 > x + 2 for q in p for x in both[1:-1]) and len(p) < 0.6 * most:
                return k
    return j


def _spacing(g: list) -> tuple:
    """Stacks with their lines close together first: those are tables, lines far apart may only frame parts of the page."""
    gaps = [b[0] - a[0] for a, b in zip(g, g[1:])]
    return (len(g) < 3, statistics.median(gaps) if gaps else 0.0)


def find(rules: list, fills: list, words: list, make_rows, gutters: list, taken: list, boxes: list = ()) -> list:
    """[(xs, ys, regions)] of the tables; `make_rows` groups words into visual rows, `taken` are boxes that are tables already."""
    out = []
    taken = list(taken)
    for g in sorted(_stacks(rules, fills), key=_spacing):
        x0, x1 = g[0][1], g[0][2]
        ys = [y for y, _, _ in g]
        free = [w for w in words if not any(b[0] - 1 <= (w.x0 + w.x1) / 2 <= b[2] + 1 and b[1] - 1 <= (w.top + w.bottom) / 2 <= b[3] + 1 for b in taken)]
        inside = [w for w in free if x0 - 1.0 <= (w.x0 + w.x1) / 2 <= x1 + 1.0]
        rows_of = lambda a, b: make_rows([w for w in inside if a <= (w.top + w.bottom) / 2 < b])
        gaps = [(a, b, rows_of(a, b)) for a, b in zip(ys, ys[1:])] + [(ys[-1], ys[-1], [])]

        def listed(rows: list) -> bool:
            """Rows of a table: most have two pieces or more, and no line of running text is among them."""
            many = [len(_runs(r)) >= 2 for r in rows]
            if len(rows) > 1 and not many[0] and any(many):        # a caption or heading over the next table's header
                a, b = rows[0], rows[1]
                loose = max(w.base for w in b) - max(w.base for w in a) > 1.35 * max(w.size for w in a)
                if loose or a[0].bold and not all(w.bold for w in b) or abs(a[0].size - b[0].size) > 0.6:
                    return False
            end = rows[-1] if rows else []
            if len(rows) > 1 and not many[-1] and end[0].x0 < x0 + 0.1 * (x1 - x0) and (all(w.bold for w in end) and not all(w.bold for w in rows[-2]) or
                                                                                      end[0].size > rows[-2][0].size + 0.6):
                return False                    # the heading of the next section, underlined
            tail = next((k for k in range(len(rows), 0, -1) if many[k - 1]), 0)
            if 0 < tail < len(rows) and rows[tail][0].x0 < x0 + 0.1 * (x1 - x0) and \
                    max(w.base for w in rows[tail]) - max(w.base for w in rows[tail - 1]) > 1.35 * max(w.size for w in rows[tail - 1]) and \
                    (len(rows) - tail >= 2 or rows[tail][0].bold):
                return False                    # a heading, caption or sentence after the last row
            if len(rows) >= 4 and many.count(False) > 0.4 * len(rows) and sum(not m and r[0].x0 < x0 + 0.1 * (x1 - x0) for m, r in zip(many, rows)) > 0.3 * len(rows):
                return False                    # running text with a word or two beside it
            prose = [r for r in rows if len(_runs(r)) == 1 and r[-1].x1 - r[0].x0 > 0.6 * (x1 - x0)]
            return bool(rows) and any(many) and not prose and (len(rows) == 1 or many[0] or len(rows) <= 3)

        def section(k: int) -> bool:
            """A row with one short text at the left between two rules ("Electrolytes"): it heads the rows below it."""
            rows = gaps[k][2]
            return len(rows) == 1 and len(_runs(rows[0])) == 1 and rows[0][0].x0 < x0 + 0.1 * (x1 - x0) and rows[0][-1].x1 < x0 + 0.6 * (x1 - x0) \
                and k + 1 < len(gaps) and listed(gaps[k + 1][2]) and not all(w.bold for w in gaps[k + 1][2][0]) \
                and rows[0][0].size <= 1.1 * gaps[k + 1][2][0][0].size
        i = 0
        while i < len(gaps):
            j = i
            while j < len(gaps) and (listed(gaps[j][2]) or j > i and section(j)) and gaps[j][1] - gaps[j][0] <= 60 * max(w.size for r in gaps[j][2] for w in r):
                j += 1
            j = _same_columns(gaps, i, j, x0, x1)
            start, i = i, max(j, i + 1)
            room = [b - max(w.bottom for r in rows for w in r) for _, b, rows in gaps[start:j] if rows]
            room = max(statistics.median(room) + 3.0, 0.0) if room else 0.0
            # the header stands above the first rule when the rule belongs to a heading, or there is none
            head_from = ys[start - 1] if start else ys[start] - 60.0
            above: list = []
            edge = ys[start]
            for r in reversed(rows_of(head_from, ys[start])):
                pieces = _runs(r)
                if above and all(w.bold for w in above[0]) and not all(w.bold for w in r):
                    break
                if not _tight(r, edge, 0.0 if above else room) or len(pieces) == 1 and (
                        not above and r[0].x0 < x0 + 0.1 * (x1 - x0) or pieces[0][-1].x1 - pieces[0][0].x0 > 0.3 * (x1 - x0) or not r[0].bold or
                        above and r[0].size > 1.1 * above[0][0].size):
                    break
                above.insert(0, r)
                edge = min(w.top for w in r)
            if j == start and not above:
                continue
            spans = [(a, b, rows) for a, b, rows in gaps[start:j]]
            if any(len(_runs(r)) >= 2 for r in above):
                spans.insert(0, (min(w.top for r in above for w in r) - 2.0, ys[start], above))
            if not spans:
                continue
            everything = [r for _, _, rows in spans for r in rows]
            if j == start:                          # one rule, under a bold header: the rows below it have none
                if not all(w.bold for r in above for w in r) or max(len(_runs(r)) for r in above) < 3:
                    continue
                open_rows = _open_rows(rows_of(ys[start], 1e9), above, x0, ys[start])
                if len(open_rows) < 3:
                    continue
                spans.append((ys[start], max(w.bottom for r in open_rows for w in r) + 2.0, open_rows))
                everything += open_rows
            xs = columns(everything, x0, x1)
            if len(xs) < 3:
                continue
            # the last rows may have no rule below them
            end, extra = spans[-1][1], []
            last_y = end
            for r in rows_of(end, end + 400.0) if j > start else []:
                step = min(w.top for w in r) - last_y
                p = _runs(r)
                hit = {sum((q[0].x0 + q[-1].x1) / 2 >= x for x in xs[1:-1]) for q in p}
                if step > 1.6 * max(w.size for w in r) or len(hit) < 2 or len(hit) != len(p) or r[0].x0 > xs[1] or \
                        len(p) < min(3, len(xs) - 1) and not (all(w.bold for w in r) and max(hit) == len(xs) - 2):
                    break
                extra.append(r)
                last_y = max(w.bottom for w in r)
            if extra and j < len(ys) and end == ys[j]:
                spans.append((end, last_y + 2.0, extra))
            xs = _under_header(spans[0][2], everything, xs)
            lines, table = [spans[0][0]], []
            groups = _group_header(spans[0][2], xs)
            for a, b, rows in spans:
                first = rows is spans[0][2]
                recs = [groups[0], groups[1]] if groups and first else [rows] if first and len(rows) <= 3 and all(
                    w.bold for r in rows for w in r) else _records(rows, xs)
                for r, nxt in zip(recs, recs[1:] + [None]):
                    table.append([w for v in r for w in v])
                    lines.append(b if nxt is None else (max(w.bottom for v in r for w in v) + min(w.top for v in nxt for w in v)) / 2)
            fill = statistics.fmean(len({sum((w.x0 + w.x1) / 2 >= x for x in xs[1:-1]) for w in r}) / (len(xs) - 1) for r in table)
            if fill < 0.6 and not all(w.bold for w in table[0]):
                continue                        # a signature block or a form with lines to write on
            pieces = [p for r in everything for p in _runs(r)]
            across = sum(any(p[0].x0 < x - 2 and p[-1].x1 > x + 2 for x in xs[1:-1]) for p in pieces)
            if across >= 0.2 * len(pieces) and across >= 3:
                continue                        # a frame around text that stands in no columns
            ticked = sum(any(0 <= p[0].x0 - c.x1 <= 2.0 * p[0].size and c.top - 2 <= (p[0].top + p[0].bottom) / 2 <= c.bottom + 2 for c in boxes) for p in pieces)
            if ticked >= 0.8 * len(pieces):
                continue                        # checkbox options in columns
            label = sum(any(p[-1].text.endswith(":") or 0 < sum(w.text.endswith(":") for w in p[:5]) for p in _runs(r)) for r in everything)
            named = all(w.bold for w in table[0]) and len(_runs(sorted(table[0], key=lambda w: w.x0))) >= 3
            if label >= 0.5 * len(everything) and not named:
                continue                        # "Label: value" lines of a form
            full = sum(len(_runs(sorted(r, key=lambda w: w.x0))) >= 2 or max(w.x1 for w in r) < x0 + 0.6 * (x1 - x0) and
                       r[0].x0 < xs[1] for r in table)
            count = sum(ys[start] - 1 <= y <= end + 1 for y in ys)
            if len(table) < 2 or full < 0.7 * len(table) or count < 2 and j > start or 1 < count < 3 and (
                    len(xs) < 4 or len(table) < 3 or not all(w.bold for w in table[0])):
                continue
            middle = lambda x: any(a - 4 <= x <= b + 4 and min(d, lines[-1]) - max(c, lines[0]) >= 0.5 * (lines[-1] - lines[0]) for a, b, c, d in gutters)
            if all(middle(x) for x in xs[1:-1]):
                continue                        # the page's text columns between two rules
            per: dict = collections.defaultdict(list)
            for r in everything:
                for p in _runs(r):
                    per[sum((p[0].x0 + p[-1].x1) / 2 >= x for x in xs[1:-1])].append(len(p))
            if all(statistics.median(v) >= 5 for v in per.values()) and count < 4:
                continue                        # running text side by side
            regions = _regions(table, xs)
            if groups:
                regions = groups[2] + [r for r in regions if r[0] > 1]
            out.append((xs, lines, regions))
            taken.append((xs[0], lines[0], xs[-1], lines[-1]))
            free = [w for w in free if not (xs[0] - 1 <= (w.x0 + w.x1) / 2 <= xs[-1] + 1 and lines[0] <= (w.top + w.bottom) / 2 <= lines[-1])]
            inside = [w for w in inside if w in free]
            while i < len(gaps) and gaps[i][0] < lines[-1] - 1.0:       # rows that are in this table begin no other
                i += 1
    return out


def _open_rows(rows: list, head: list, x0: float, top: float) -> list:
    """The rows under a header's rule that go on at one distance: every one begins at the left with two pieces or more, or stands close
    to one that does (a wrapped cell)."""
    out: list = []
    last, most = top, max(len(_runs(r)) for r in head)
    for r in rows:
        size = max(w.size for w in r)
        if min(w.top for w in r) - last > 2.2 * size:
            break
        n = len(_runs(r))
        if n < max(2, 0.4 * most) and (r[0].x0 < x0 + 12 and not r[0].bold or r[0].size > 1.1 * size):
            break
        if any(w.text.endswith(":") for w in r[:3]):
            break
        out.append(r)
        last = max(last, max(w.bottom for w in r))
    while out and len(_runs(out[-1])) < 2:
        out.pop()
    return out


def _group_header(rows: list, xs: list):
    """A header in two rows ("Fixed charge" over "Water | Wastewater"): (upper rows, lower rows, the regions of both), or None."""
    if len(rows) < 2 or len(xs) < 4 or not all(w.bold for r in rows for w in r):
        return None
    at = lambda p: sum((p[0].x0 + p[-1].x1) / 2 >= x for x in xs[1:-1])
    low, high = _runs(rows[-1]), [p for r in rows[:-1] for p in _runs(r)]
    under = {at(p): p for p in low}
    over = [p for p in high if any(p[0].x0 < x - 1 and p[-1].x1 > x + 1 for x in xs[1:-1])]
    middle = lambda p: (p[0].x0 + p[-1].x1) / 2
    more = [p for p in high if p not in over and at(p) in under and at(p) + 1 in under and abs(middle(under[at(p)]) - middle(p)) > 6]
    if not over:
        return None
    spans: dict = {}
    for k, p in enumerate(over + more):             # the neighbouring columns whose middle is nearest to that of the heading over them
        some = [(a, b) for a in range(len(xs) - 1) for b in range(a + 1, len(xs) - 1) if all(c in under for c in range(a, b + 1))
                and not any(c in v for v in spans.values() for c in range(a, b + 1))]
        if not some:
            continue
        off = lambda q: abs((under[q[0]][0].x0 + under[q[1]][-1].x1) / 2 - middle(p))
        a, b = min(some, key=lambda q: (off(q), q[1] - q[0]))
        if off((a, b)) <= 0.25 * (xs[b + 1] - xs[a]):
            spans[k] = list(range(a, b + 1))
    if not spans or any(k not in spans for k in range(len(over))):
        return None
    grouped = {c for v in spans.values() for c in v}
    over = [p for k, p in enumerate(over + more) if k in spans]
    alone = [c for c in range(len(xs) - 1) if c not in grouped]
    under = {c: p for c, p in under.items() if c in grouped}
    regions = [(0, 1, min(v), max(v) + 1) for v in spans.values()] + [(1, 2, c, c + 1) for c in under]
    regions += [(0, 2, c, c + 1) for c in alone]
    top = [[w for w in r if any(w in p for p in over)] for r in rows[:-1]]
    side = [w for r in rows[:-1] for w in r if not any(w in p for p in over)]
    return [r for r in top if r], [rows[-1] + side], sorted(regions)


def _under_header(head: list, rows: list, xs: list) -> list:
    """A column with nothing over it in a bold header row, beside one that has, is part of that one: the box and the word of
    a checkbox ("Yes [x]") stand apart like two columns."""
    if len(xs) < 5 or not all(w.bold for r in head for w in r):
        return xs
    at = lambda w: sum((w.x0 + w.x1) / 2 >= x for x in xs[1:-1])
    named = {at(w) for r in head for w in r}
    if len(named) < 3:
        return xs
    lone = [c for c in range(1, len(xs) - 1) if c not in named and c - 1 in named and
            all(len(" ".join(w.text for w in r if at(w) == c)) <= 4 for r in rows)]
    return [x for k, x in enumerate(xs) if k not in lone]


def split_rows(xs: list, ys: list, regions: list, words: list, make_rows) -> tuple:
    """(ys, regions) of a ruled grid whose vertical lines run on where no line separates the rows: a band with three or more
    rows of figures becomes that many rows."""
    if any(r1 - r0 > 1 or c1 - c0 > 1 for r0, r1, c0, c1 in regions):
        return ys, regions
    lines, cells = [ys[0]], len(xs) - 1
    for a, b in zip(ys, ys[1:]):
        rows = make_rows([w for w in words if xs[0] <= (w.x0 + w.x1) / 2 <= xs[-1] and a <= (w.top + w.bottom) / 2 < b])
        at = lambda w: sum((w.x0 + w.x1) / 2 >= x for x in xs[1:-1])
        full = [r for r in rows if len({at(w) for w in r}) >= max(2, 0.75 * cells) and any(at(w) == cells - 1 and any(c.isdigit() for c in w.text) for w in r)]
        step = [max(w.base for w in q) - max(w.base for w in p) for p, q in zip(rows, rows[1:])]
        if cells >= 3 and len(rows) >= 3 and len(full) == len(rows) and min(step) > 1.35 * max(w.size for r in rows for w in r):
            lines += [(max(w.bottom for w in p) + min(w.top for w in q)) / 2 for p, q in zip(rows, rows[1:])]
        lines.append(b)
    if len(lines) == len(ys):
        return ys, regions
    return lines, [(r, r + 1, c, c + 1) for r in range(len(lines) - 1) for c in range(cells)]


def _regions(table: list, xs: list) -> list:
    """One region per cell; a label that reaches over columns ("Renewal discount 5%" beside the amount) is merged over them."""
    regions = []
    for r, words in enumerate(table):
        done = 0
        pieces = _runs(sorted(words, key=lambda w: w.x0))
        if len(pieces) == 1 and pieces[0][0].x0 < xs[1] and (words[0].bold or pieces[0][-1].x1 > xs[1] + 1):
            regions.append((r, r + 1, 0, len(xs) - 1))          # a section row
            continue
        # only a row that begins with empty cells holds such labels: elsewhere text over a boundary is a long cell
        first = min(w.x0 for w in words)
        if first >= xs[1]:
            piece = _runs(sorted(words, key=lambda w: w.x0))[0]
            a, b = sum(piece[0].x0 >= x - 1 for x in xs[1:-1]), sum(piece[-1].x1 > x + 1 for x in xs[1:-1])
            if b > a or a >= 2:
                regions.append((r, r + 1, 0, b + 1))
                done = b + 1
        regions += [(r, r + 1, c, c + 1) for c in range(done, len(xs) - 1)]
    return regions
