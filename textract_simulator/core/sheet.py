"""One page of a response as lines with places, for the readers of invoices, identity papers and loan papers."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .emit import _f32


@dataclass
class Bit:
    """A piece of text on the page: its WORD blocks."""
    words: list

    @property
    def text(self) -> str:
        out, last = "", None
        for w in self.words:
            top = w["Geometry"]["BoundingBox"]["Top"]
            size = w["Geometry"]["BoundingBox"]["Height"]
            out += w["Text"] if last is None else ("\n" if top - last > 0.9 * size else " ") + w["Text"]
            last = top if last is None or top - last > 0.9 * size else last
        return out

    @property
    def flat(self) -> str:
        return " ".join(w["Text"] for w in self.words)

    def box(self) -> tuple:
        b = [w["Geometry"]["BoundingBox"] for w in self.words]
        return (min(x["Left"] for x in b), min(x["Top"] for x in b), max(x["Left"] + x["Width"] for x in b),
                max(x["Top"] + x["Height"] for x in b))

    def cut(self, start: int, end: int) -> "Bit":
        """The words that characters start..end of `flat` belong to."""
        at, out = 0, []
        for w in self.words:
            if at < end and at + len(w["Text"]) > start:
                out.append(w)
            at += len(w["Text"]) + 1
        return Bit(out)


def geometry(box: tuple) -> dict:
    x0, y0, x1, y1 = box
    return {"BoundingBox": {"Width": _f32(x1 - x0), "Height": _f32(y1 - y0), "Left": _f32(x0), "Top": _f32(y0)},
            "Polygon": [{"X": _f32(x), "Y": _f32(y)} for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]}


class Sheet:
    def __init__(self, blocks: list):
        self.blocks = blocks
        self.by_id = {b["Id"]: b for b in blocks}
        self.lines = sorted((Bit(ws) for b in blocks if b["BlockType"] == "LINE" and (ws := self._words(b))),
                            key=lambda b: (round(b.box()[1], 3), b.box()[0]))
        self.tables = [self._table(t) for t in blocks if t["BlockType"] == "TABLE"]
        self.merged = [Bit(ws) for t in blocks if t["BlockType"] == "TABLE" for m in self._kids(t, "MERGED_CELL")
                       if (ws := [w for c in self._kids(m) for w in self._words(c)])]
        self.pairs = []
        for k in (b for b in blocks if b["BlockType"] == "KEY_VALUE_SET" and "KEY" in (b.get("EntityTypes") or [])):
            value = [w for v in self._kids(k, "VALUE") for w in self._words(v)]
            if self._words(k):
                self.pairs.append((Bit(self._words(k)), Bit(value)))
        self.cell_words = {w["Id"] for _, rows in self.tables for row in rows for c in row.values() for w in c.words}

    def _kids(self, b: dict, kind: str = "CHILD") -> list:
        return [self.by_id[i] for r in b.get("Relationships") or [] if r["Type"] == kind for i in r["Ids"] if i in self.by_id]

    def _words(self, b: dict) -> list:
        return [w for w in self._kids(b) if w["BlockType"] == "WORD"]

    def _table(self, t: dict) -> tuple:
        """(numbers of its header rows, [{column: Bit}] per row)."""
        rows: dict = {}
        heads = set()
        for c in self._kids(t):
            if c["BlockType"] == "CELL":
                rows.setdefault(c["RowIndex"], {})[c["ColumnIndex"]] = Bit(self._words(c))
                if "COLUMN_HEADER" in (c.get("EntityTypes") or []):
                    heads.add(c["RowIndex"])
        order = sorted(rows)
        return {order.index(h) for h in heads}, [rows[k] for k in order]

    def rows(self) -> list:
        """The lines that stand on one height, left to right."""
        out: list = []
        for b in self.lines:
            x0, y0, x1, y1 = b.box()
            row = next((r for r in out if min(r[0].box()[3], y1) - max(r[0].box()[1], y0) > 0.55 * min(y1 - y0, r[0].box()[3] - r[0].box()[1])), None)
            if row:
                row.append(b)
            else:
                out.append([b])
        return [sorted(r, key=lambda b: b.box()[0]) for r in out]

    def under(self, head: Bit, most: int = 6) -> list:
        """The lines below a heading, in its column, down to a gap or the next heading."""
        x0, y0, x1, y1 = head.box()
        out, bottom, step = [], y1, None
        for b in self.lines:
            a0, b0, _, b1 = b.box()
            if b0 < y0 + 0.5 * (y1 - y0) or abs(a0 - x0) > 0.025 or len(out) == most or b is head:
                continue
            if b0 - bottom > (2.4 * (b1 - b0) if step is None else max(1.6 * (b1 - b0), 1.6 * step)):
                break
            step = max(b0 - bottom, 0)
            out.append(b)
            bottom = b1
        return out


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def iso(text: str) -> str:
    """A date as AnalyzeID normalises it ("2031-06-14T00:00:00"), or ""."""
    if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", text):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text):
        y, mo, d = int(m[3]), int(m[1]), int(m[2])
    elif m := re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})", text):
        y, mo, d = int(m[3]), MONTHS.index(m[2].lower()) + 1 if m[2].lower() in MONTHS else 0, int(m[1])
    elif m := re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", text):
        y, mo, d = int(m[3]), MONTHS.index(m[1].lower()) + 1 if m[1].lower() in MONTHS else 0, int(m[2])
    else:
        return ""
    return f"{y:04d}-{mo:02d}-{d:02d}T00:00:00" if 1 <= mo <= 12 and 1 <= d <= 31 else ""
