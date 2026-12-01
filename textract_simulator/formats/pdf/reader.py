"""Read a PDF page's text layer and drawing with pdfplumber: words with their font, size and baseline, table rulings,
cell shading, pictures, checkbox glyphs and checkbox widgets. Coordinates are points from the page's top left."""
from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

CHECK_GLYPHS = {"☐": False, "☑": True, "☒": True}
# bullet glyphs of list labels; Word's PDFs print Symbol-font bullets as private-use U+F0B7 / U+F0A7
BULLETS = frozenset("•▪●◦‣⁃∙■□‧")
_SUBSET = re.compile(r"^[A-Z]{6}\+")
_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
                            "ﬅ": "st", "ﬆ": "st"})


@dataclass
class PdfWord:
    text: str
    x0: float
    x1: float
    top: float          # font box (ascent to descent), as pdfplumber gives it
    bottom: float
    base: float         # baseline
    size: float
    font: str           # font name without the subset prefix, e.g. "Calibri-Bold"
    bold: bool
    italic: bool

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class Seg:
    """A straight ruling: horizontal (pos = y, a..b = x range) or vertical (pos = x, a..b = y range)."""
    horizontal: bool
    pos: float
    a: float
    b: float


@dataclass
class Fill:
    x0: float
    top: float
    x1: float
    bottom: float
    colour: Optional[tuple]

    @property
    def tinted(self) -> bool:
        c = self.colour
        if not c:
            return False
        vals = list(c) if isinstance(c, (list, tuple)) else [c]
        return any(v < 0.97 for v in vals if isinstance(v, (int, float)))


@dataclass
class Checkbox:
    x0: float
    top: float
    x1: float
    bottom: float
    checked: bool
    base: Optional[float] = None      # glyph baseline (None for drawn squares and widgets)
    size: float = 0.0
    font: str = ""


@dataclass
class PdfPage:
    idx: int
    width: float
    height: float
    words: list = field(default_factory=list)
    hsegs: list = field(default_factory=list)
    vsegs: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    images: list = field(default_factory=list)      # (x0, top, x1, bottom)
    checkboxes: list = field(default_factory=list)
    has_graphics: bool = False


def _font_name(name: str) -> str:
    return _SUBSET.sub("", name or "")


def _is_bold(name: str) -> bool:
    n = name.lower()
    return any(k in n for k in ("bold", "black", "heavy", "semibold", "demi"))


def _is_italic(name: str) -> bool:
    n = name.lower()
    return "italic" in n or "oblique" in n


def _baseline(ch: dict) -> float:
    """Baseline from the glyph's text matrix: the font box bottom minus the descent below the origin."""
    m = ch.get("matrix")
    if not m:
        return ch["bottom"]
    return ch["bottom"] - (m[5] - ch["y0"])


def _word(chars: list) -> Optional[PdfWord]:
    """One word from its characters: size, font and baseline of its body characters (not super- or subscripts)."""
    text = unicodedata.normalize("NFC", "".join(c["text"] for c in chars)).translate(_LIGATURES)
    if not text.strip():
        return None
    size = statistics.median_high(c["size"] for c in chars)
    body = [c for c in chars if c["size"] >= size * 0.9] or chars
    fonts = [_font_name(c["fontname"]) for c in body]
    font = max(set(fonts), key=fonts.count)
    return PdfWord(text, min(c["x0"] for c in chars), max(c["x1"] for c in chars), min(c["top"] for c in chars),
                   max(c["bottom"] for c in chars), _baseline(body[0]), size, font,
                   sum(_is_bold(_font_name(c["fontname"])) for c in body) * 2 > len(body),
                   sum(_is_italic(_font_name(c["fontname"])) for c in body) * 2 > len(body))


# glyph codes pdfminer cannot map to Unicode in a standard (not embedded) font: ReportLab writes "•" as code 127 of
# its WinAnsi encoding, which the standard WinAnsiEncoding leaves undefined
_UNMAPPED = {"(cid:127)": "\u2022"}


def _white(colour) -> bool:
    """A fill colour that paints white (gray 1, RGB 1 1 1, CMYK 0 0 0 0)."""
    if colour is None:
        return False
    v = tuple(colour) if isinstance(colour, (list, tuple)) else (colour,)
    return (len(v) in (1, 3) and all(x >= 0.98 for x in v)) or (len(v) == 4 and all(x <= 0.02 for x in v))


def read_page(page, idx: int) -> PdfPage:
    """One pdfplumber page -> PdfPage."""
    pg = PdfPage(idx, float(page.width), float(page.height))
    for c in page.chars:
        c["text"] = _UNMAPPED.get(c["text"], c["text"])
    words = page.extract_words(keep_blank_chars=False, use_text_flow=False, return_chars=True,
                               x_tolerance=3, y_tolerance=3)
    for w in words:
        chars = [c for c in w["chars"] if c.get("upright", True)]
        if not chars:
            continue
        # a checkbox glyph is a selection element, not part of a word; the rest of the word stays a word
        run: list = []
        for c in chars:
            if c["text"] in CHECK_GLYPHS:
                if run:
                    wd = _word(run)
                    if wd:
                        pg.words.append(wd)
                    run = []
                pg.checkboxes.append(Checkbox(c["x0"], c["top"], c["x1"], c["bottom"], CHECK_GLYPHS[c["text"]],
                                              _baseline(c), c["size"], _font_name(c["fontname"])))
            else:
                run.append(c)
        if run:
            wd = _word(run)
            if wd:
                pg.words.append(wd)
    for r in page.rects:
        w, h = r["x1"] - r["x0"], r["bottom"] - r["top"]
        thin = min(w, h) <= 2.0 and max(w, h) >= 3.0
        if thin:
            if w >= h:
                pg.hsegs.append(Seg(True, (r["top"] + r["bottom"]) / 2, r["x0"], r["x1"]))
            else:
                pg.vsegs.append(Seg(False, (r["x0"] + r["x1"]) / 2, r["top"], r["bottom"]))
        elif (r.get("stroke") and (not r.get("fill") or _white(r.get("non_stroking_color")))
              and 5.0 <= w <= 16.0 and 5.0 <= h <= 16.0 and abs(w - h) < 2.0):
            # a small empty square (unfilled, or filled white as ReportLab draws one) is a drawn checkbox
            pg.checkboxes.append(Checkbox(r["x0"], r["top"], r["x1"], r["bottom"], False))
            continue
        elif r.get("stroke"):
            pg.hsegs += [Seg(True, r["top"], r["x0"], r["x1"]), Seg(True, r["bottom"], r["x0"], r["x1"])]
            pg.vsegs += [Seg(False, r["x0"], r["top"], r["bottom"]), Seg(False, r["x1"], r["top"], r["bottom"])]
        if r.get("fill") and not thin:
            pg.fills.append(Fill(r["x0"], r["top"], r["x1"], r["bottom"], r.get("non_stroking_color")))
    diagonals = []
    for ln in page.lines:
        x0, x1, t, b = ln["x0"], ln["x1"], ln["top"], ln["bottom"]
        if abs(b - t) <= 1.0 and x1 - x0 >= 3.0:
            pg.hsegs.append(Seg(True, (t + b) / 2, x0, x1))
        elif abs(x1 - x0) <= 1.0 and b - t >= 3.0:
            pg.vsegs.append(Seg(False, (x0 + x1) / 2, t, b))
        else:
            diagonals.append((x0, t, x1, b))
    # a drawn square with a cross or tick inside, or a character inside, is checked
    for cb in pg.checkboxes:
        if cb.base is None:
            inside = any(cb.x0 - 1 <= (d[0] + d[2]) / 2 <= cb.x1 + 1
                         and cb.top - 1 <= (d[1] + d[3]) / 2 <= cb.bottom + 1
                         for d in diagonals)
            inside = inside or any(cb.x0 <= (c["x0"] + c["x1"]) / 2 <= cb.x1 and cb.top <= (c["top"] + c["bottom"]) / 2
                                   <= cb.bottom for c in page.chars if c["text"].strip())
            cb.checked = cb.checked or inside
    for c in page.curves:
        if c.get("x1", 0) - c.get("x0", 0) > 2 or c.get("bottom", 0) - c.get("top", 0) > 2:
            pg.has_graphics = True
            break
    # form-field checkboxes (AcroForm widgets): the box is drawn by the widget's appearance, not the page content
    for a in page.annots or []:
        data = a.get("data") or {}
        ft, ff = _name(data.get("FT")), data.get("Ff") or 0
        if ft == "Btn" and not (int(ff) & (1 << 15)) and not (int(ff) & (1 << 16)):
            state = _name(data.get("AS") or data.get("V"))
            pg.checkboxes.append(Checkbox(a["x0"], a["top"], a["x1"], a["bottom"], bool(state) and state != "Off"))
    pg.images = [(im["x0"], im["top"], im["x1"], im["bottom"]) for im in page.images]
    pg.has_graphics = pg.has_graphics or bool(pg.images or pg.fills or pg.hsegs or pg.vsegs or page.rects)
    return pg


def _name(v) -> str:
    """A PDF name object (or bytes / str) as plain text without the slash."""
    if v is None:
        return ""
    name = getattr(v, "name", v)
    if isinstance(name, bytes):
        name = name.decode("latin-1")
    return str(name).lstrip("/")
