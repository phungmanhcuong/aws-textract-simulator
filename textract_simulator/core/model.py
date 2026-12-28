"""Format-neutral page model: what a format simulator produces and core.emit turns into Textract blocks."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


class _WordOut:
    """x, y, w, h: the layout box (font ascent to descent) that row and cell decisions use. iy, ih: top and height of
    the box the WORD's Geometry gets (real Textract boxes the ink); the layout box when a format gives none."""
    __slots__ = ("text", "x", "y", "w", "h", "id", "iy", "ih")

    def __init__(self, text, x, y, w, h, ink: Optional[tuple] = None):
        self.text, self.x, self.y, self.w, self.h, self.id = text, x, y, w, h, None
        self.iy, self.ih = ink if ink is not None else (y, h)

    def ink(self) -> tuple:
        return (self.x, self.iy, self.w, self.ih)


class _SelOut:
    __slots__ = ("x", "y", "w", "h", "selected", "id")

    def __init__(self, x, y, w, h, selected):
        self.x, self.y, self.w, self.h, self.selected, self.id = x, y, w, h, selected, None


def _union(boxes) -> tuple:
    boxes = list(boxes)
    if not boxes:
        return (0.0, 0.0, 0.0, 0.0)
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return (x0, y0, x1 - x0, y1 - y0)


class _LineOut:
    """marks: boxes of printed glyphs on the line that are not WORDs (bullets, "____" runs). style: how it is set (bold,
    font, size), when the format knows it: a form tells its labels from its values by that. turn: the word at which the style
    of a line changes, once ("Phone 555-0176"), or 0."""
    __slots__ = ("words", "id", "marks", "style", "turn")

    def __init__(self, words):
        self.words, self.id, self.marks, self.style, self.turn = words, None, [], None, 0

    def box(self):
        return _union((w.x, w.y, w.w, w.h) for w in self.words)

    def ink(self):
        """A real LINE box is the union of its WORD boxes (1,255 of 1,255 in the real responses)."""
        return _union(w.ink() for w in self.words)


@dataclass
class _Rec:
    kind: str
    lines: list
    box: Optional[tuple] = None
    group: Optional[int] = None     # regions with the same group on a page become one layout block

    def bbox(self):
        return self.box if self.box else _union(l.box() for l in self.lines)

    def ink(self):
        """Output box: a real text layout block covers its LINE boxes (within 0.33 pt per edge) and the printed marks
        that are not WORDs (the bullet of 19 of 19 list items, the "____" runs of 3 of 3 key/value blocks)."""
        if self.box:
            return self.box
        return _union([l.ink() for l in self.lines] + [m for l in self.lines for m in l.marks])


@dataclass
class _CellOut:
    x: float
    y: float
    w: float
    h: float
    row: int
    rows: int
    header: bool
    origin: Any                 # the format's own cell object (not used by core.emit)
    words: list = field(default_factory=list)
    sels: list = field(default_factory=list)
    bold: bool = False          # all text in the cell is bold (header-row evidence)
    shaded: bool = False        # the cell has a fill colour (header-row evidence)


@dataclass
class TableInfo:
    """Facts about one source table, shared by the per-page fragments it is split into."""
    first_row_styled: bool = False          # the source styles its first row as a header row
    has_header: bool = False                # set when the first fragment is emitted, read by later fragments
    title_placed: Optional[list] = None     # [(page, [line, ...])] of the title paragraph, filled during layout
    footer_placed: Optional[list] = None    # same for the footer paragraph


@dataclass
class _TableOut:
    info: TableInfo
    cells: list
    row_ys: list
    first: bool
    last: bool = False
    lines: list = field(default_factory=list)
    head_rows: set = field(default_factory=set)   # header rows found when the table is emitted


class _Page:
    def __init__(self, idx, sect: Any, number: int, si: int, first: bool):
        self.idx, self.sect, self.number, self.si, self.first = idx, sect, number, si, first
        self.pw, self.ph = sect.page_w, sect.page_h
        self.lines = {"head": [], "body": [], "foot": []}
        self.recs = {"head": [], "body": [], "foot": []}
        self.tables: list = []
        self.sels: list = []        # checkboxes outside tables (returned with FORMS only)
        self.signatures: list = []  # (x, y, w, h) of handwritten signatures (returned with SIGNATURES)
        self.spaces: list = []      # (x, y, w, h, boxed) of drawn lines and empty or filled boxes to write in
        self.fn_ids: list = []
        self.fn_seen: set = set()
        self.fn_h = 0.0


# Public names for format authors: a format simulator lays its document out into Page objects holding Line/Word
# objects (zones "head", "body", "foot"), TableFragment objects and LayoutRegion records, then calls
# core.emit.build_response(pages, feature_types, response, confidence, seed).
Page = _Page
Line = _LineOut
Word = _WordOut
Selection = _SelOut
Cell = _CellOut
TableFragment = _TableOut
LayoutRegion = _Rec
