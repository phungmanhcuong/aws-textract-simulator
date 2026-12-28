"""Read a PDF page's text layer and drawing with pdfplumber: words with their font, size and baseline, table rulings,
cell shading, pictures, checkbox glyphs and checkbox widgets. Coordinates are points from the page's top left."""
from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from ...core.signatures import H, W, joined, like_a_signature

CHECK_GLYPHS = {"☐": False, "☑": True, "☒": True}
# bullet glyphs of list labels; Word's PDFs print Symbol-font bullets as private-use U+F0B7 / U+F0A7
BULLETS = frozenset("•▪●◦‣⁃∙■□‧")
WEAK_BULLETS = frozenset("·–-")   # a middle dot or a dash is a bullet only where a LINE starts (PyMuPDF's
#                                        Base-14 "•"; ReportLab second-level "–" items)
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
    tone: tuple = ()    # its colour, rounded
    brk: bool = False   # starts a new LINE: the gap before it crosses a column gutter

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
    signatures: list = field(default_factory=list)  # (x0, x1, top, bottom) boxes of handwritten signatures
    gutters: list = field(default_factory=list)     # (x0, x1) strips between text columns (set by the layout)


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
                   sum(_is_italic(_font_name(c["fontname"])) for c in body) * 2 > len(body), _tone(body[0].get("non_stroking_color")))


def _tone(colour) -> tuple:
    """A colour in steps of a tenth, () for black."""
    vals = colour if isinstance(colour, (list, tuple)) else [colour]
    vals = tuple(round(v, 1) for v in vals if isinstance(v, (int, float)))
    return () if not vals or len(vals) < 4 and max(vals) < 0.15 or len(vals) == 4 and vals[3] > 0.85 else vals


def _split_glued(chars: list) -> list:
    """The words in a run of characters that pdfplumber took for one: a PDF that places every piece of text itself may
    leave the space out ("Full Name:" in bold, then "Catherine" 2.6 pt further). A gap counts as a space when it is
    wider than a fifth of the font size and clearly wider than the other gaps of the run (letter-spaced headings have
    even gaps), or a seventh where the font changes."""
    if len(chars) < 2:
        return [chars]
    gaps = [b["x0"] - a["x1"] for a, b in zip(chars, chars[1:])]
    usual = max(0.0, statistics.median(gaps)) if len(gaps) > 2 else 0.0
    out = [[chars[0]]]
    for gap, a, b in zip(gaps, chars, chars[1:]):
        size = max(a["size"], b["size"])
        enough = 0.14 if a["fontname"] != b["fontname"] else 0.2
        if gap > enough * size and gap > 2.5 * usual + 0.02 * size:
            out.append([])
        out[-1].append(b)
    return out


# glyph codes pdfminer cannot map to Unicode in a standard (not embedded) font: ReportLab writes "•" as code 127 of
# its WinAnsi encoding, which the standard WinAnsiEncoding leaves undefined
_UNMAPPED = {"(cid:127)": "\u2022"}


def _white(colour) -> bool:
    """A fill colour that paints white (gray 1, RGB 1 1 1, CMYK 0 0 0 0)."""
    if colour is None:
        return False
    v = tuple(colour) if isinstance(colour, (list, tuple)) else (colour,)
    return (len(v) in (1, 3) and all(x >= 0.98 for x in v)) or (len(v) == 4 and all(x <= 0.02 for x in v))


def _ligatures(page, pdfium_page):
    """Ligature glyphs that pdfminer decodes wrongly ("operaHonal": Calibri's "ti" in Apple Pages' PDFs, which carry
    no Unicode for them): PDFium reads the same glyph as its letters; where PDFium finds letters inside one pdfminer
    character's box that differ from it, they replace it."""
    tp = pdfium_page.get_textpage()
    buckets: dict = {}
    for i in range(tp.count_chars()):
        ch = tp.get_text_range(i, 1)
        if not ch or ch.isspace():
            continue
        left, bottom, right, top = tp.get_charbox(i)
        cx, cy = (left + right) / 2, (bottom + top) / 2
        buckets.setdefault(int(cy // 4), []).append((cx, cy, ch))
    for c in page.chars:
        x0, x1, y0, y1 = c["x0"], c["x1"], c["y0"], c["y1"]
        hits = [h for k in range(int(y0 // 4) - 1, int(y1 // 4) + 2) for h in buckets.get(k, [])
                if x0 - 0.3 <= h[0] <= x1 + 0.3 and y0 - 1 <= h[1] <= y1 + 1]
        text = "".join(h[2] for h in sorted(hits)).translate(_LIGATURES)
        if len(c["text"]) != 1 or not text.isalpha() or c["text"] in CHECK_GLYPHS or c["text"] in BULLETS:
            continue
        # only embedded (subset) fonts: for a standard font PDFium lays text out with a system substitute whose
        # widths differ by platform (Linux vs macOS), so its letters can fall into the wrong character's box
        if not _SUBSET.match(c.get("fontname") or ""):
            continue
        # a ligature read as its letters, or a single letter where pdfminer has another character (Pages' alternate
        # "f" glyph in Cambria decodes as "." or "U": "Con.irmation", "chaUing")
        if len(text) >= 2 or text != c["text"]:
            c["text"] = text


def read_page(page, idx: int, pdfium_page=None) -> PdfPage:
    """One pdfplumber page -> PdfPage (pdfium_page: the same page opened with pypdfium2, to repair ligatures)."""
    pg = PdfPage(idx, float(page.width), float(page.height))
    if pdfium_page is not None:
        _ligatures(page, pdfium_page)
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
                pg.words += [wd for part in _split_glued(run) if (wd := _word(part))] if run else []
                run = []
                pg.checkboxes.append(Checkbox(c["x0"], c["top"], c["x1"], c["bottom"], CHECK_GLYPHS[c["text"]],
                                              _baseline(c), c["size"], _font_name(c["fontname"])))
            else:
                run.append(c)
        if run:
            pg.words += [wd for part in _split_glued(run) if (wd := _word(part))]
    rects, diagonals, rounded, dots = list(page.rects), [], [], []
    # general paths (PyMuPDF and other producers draw boxes as m/l/h paths, Chrome rounds its checkboxes): an
    # axis-aligned closed four-corner path is a rectangle, other axis-aligned pieces are rulings; a small closed
    # square-ish path with curves is a checkbox outline; any other small path may be a check mark
    for c in page.curves:
        for kind, piece in _path_pieces(c):
            if kind == "rect":
                rects.append(piece)
            elif kind == "seg":
                (pg.hsegs if piece.horizontal else pg.vsegs).append(piece)
            elif kind == "round":
                rounded.append(piece)
            elif kind == "dot":
                dots.append(piece)
            else:
                diagonals.append(piece)
    for r in rects:
        w, h = r["x1"] - r["x0"], r["bottom"] - r["top"]
        if r.get("fill") and 1.5 <= w <= 5.0 and 1.5 <= h <= 5.0 and abs(w - h) < 1.0:
            dots.append((r["x0"], r["top"], r["x1"], r["bottom"]))      # a square bullet
            continue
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
    for x0, top, x1, bottom, checked in _checkbox_outlines(rounded):
        pg.checkboxes.append(Checkbox(x0, top, x1, bottom, checked))
    _drawn_bullets(pg, dots)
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
        ft, ff = _name(_inherited(data, "FT")), _inherited(data, "Ff") or 0
        if ft == "Btn" and not (int(ff) & (1 << 15)) and not (int(ff) & (1 << 16)):
            state = _name(data.get("AS") or data.get("V"))
            pg.checkboxes.append(Checkbox(a["x0"], a["top"], a["x1"], a["bottom"], bool(state) and state != "Off"))
    # one checkbox drawn twice (a widget over a drawn square, ReportLab's acroForm): keep one, the widget's state wins
    # (widgets are read last)
    kept: list = []
    for cb in reversed(pg.checkboxes):
        if not any(min(cb.x1, k.x1) - max(cb.x0, k.x0) > 0.5 * (cb.x1 - cb.x0) and
                   min(cb.bottom, k.bottom) - max(cb.top, k.top) > 0.5 * (cb.bottom - cb.top) for k in kept):
            kept.append(cb)
    pg.checkboxes = list(reversed(kept))
    drawn = [c for c in page.curves if not c.get("fill") and like_a_signature([(p[0], p[1]) for p in c["pts"]])]
    pg.signatures = joined([(c["x0"], c["top"], c["x1"], c["bottom"]) for c in drawn] + _signed_pictures(page))
    pg.images = [(im["x0"], im["top"], im["x1"], im["bottom"]) for im in page.images]
    pg.has_graphics = pg.has_graphics or bool(pg.images or pg.fills or pg.hsegs or pg.vsegs or page.rects)
    return pg


def _signed_pictures(page) -> list:
    """Boxes of the ink of small pictures that hold a scanned or drawn signature (needs OpenCV, the [ocr] extra)."""
    small = [im for im in page.images if W[0] <= im["x1"] - im["x0"] <= W[1] * 1.3 and H[0] <= im["bottom"] - im["top"] <= H[1] * 1.3
             and im["x1"] - im["x0"] > im["bottom"] - im["top"]]
    if not small:
        return []
    try:
        import numpy as np

        from ..image.strokes import scribbles
    except ImportError:
        return []
    out = []
    for im in small:
        pic = page.crop((max(0, im["x0"]), max(0, im["top"]), min(page.width, im["x1"]), min(page.height, im["bottom"]))) \
            .to_image(resolution=200).original.convert("L")
        out += [(im["x0"] + a, im["top"] + b, im["x0"] + c, im["top"] + d) for a, b, c, d in scribbles(np.asarray(pic), 200 / 72)]
    return out


def _path_pieces(c: dict) -> list:
    """A pdfplumber curve split into its subpaths: ("rect", rect-like dict), ("seg", Seg), ("round", (x0, top, x1,
    bottom, filled-colour or None, stroked)) or ("other", bbox)."""
    subs, cur, curved = [], [], []
    for cmd in c.get("path") or []:
        op = cmd[0]
        if op == "m":
            if len(cur) > 1:
                subs.append((cur, any(curved)))
            cur, curved = [cmd[-1]], [False]
        elif op in ("l", "c", "v", "y") and cur:
            cur.append(cmd[-1])
            curved.append(op != "l")
        elif op == "h" and cur and cur[-1] != cur[0]:
            cur.append(cur[0])
            curved.append(False)
    if len(cur) > 1:
        subs.append((cur, any(curved)))
    out = []
    fill_colour = c.get("non_stroking_color") if c.get("fill") else None
    for pts, is_curved in subs:
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        x0, x1, top, bottom = min(xs), max(xs), min(ys), max(ys)
        w, h = x1 - x0, bottom - top
        closed = abs(pts[0][0] - pts[-1][0]) <= 0.5 and abs(pts[0][1] - pts[-1][1]) <= 0.5
        axis = not is_curved and all(abs(a[0] - b[0]) <= 0.5 or abs(a[1] - b[1]) <= 0.5 for a, b in zip(pts, pts[1:]))
        if axis and closed and len({(round(q[0], 1), round(q[1], 1)) for q in pts}) == 4:
            out.append(("rect", {"x0": x0, "top": top, "x1": x1, "bottom": bottom, "stroke": c.get("stroke"),
                                 "fill": c.get("fill"), "non_stroking_color": c.get("non_stroking_color")}))
        elif axis:
            if c.get("stroke"):
                for a, b in zip(pts, pts[1:]):
                    if abs(a[1] - b[1]) <= 0.5 and abs(a[0] - b[0]) >= 3.0:
                        out.append(("seg", Seg(True, (a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0]))))
                    elif abs(a[0] - b[0]) <= 0.5 and abs(a[1] - b[1]) >= 3.0:
                        out.append(("seg", Seg(False, (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1]))))
        elif closed and 5.0 <= w <= 16.0 and 5.0 <= h <= 16.0 and abs(w - h) < 2.0:
            out.append(("round", (x0, top, x1, bottom, fill_colour, bool(c.get("stroke")))))
        elif closed and 1.5 <= w <= 5.0 and 1.5 <= h <= 5.0 and abs(w - h) < 1.0:
            out.append(("dot", (x0, top, x1, bottom)))
        elif w <= 16.0 and h <= 16.0:
            out.append(("other", (x0, top, x1, bottom)))
    return out


def _drawn_bullets(pg: PdfPage, dots: list):
    """Bullets drawn as small discs, circles or squares (Chrome draws list markers that way): a dot level with a
    word's middle, just left of it, becomes a "•" word of that word's line."""
    for x0, top, x1, bottom in dots:
        cy = (top + bottom) / 2
        right = [w for w in pg.words if w.top <= cy <= w.bottom and 0 <= w.x0 - x1 <= 3.0 * w.size
                 and abs(cy - (w.base - 0.3 * w.size)) <= 0.3 * w.size]
        if not right:
            continue
        w = min(right, key=lambda w: w.x0)
        if any(o.x1 <= w.x0 and o.x1 > x0 - 2 and o.top <= cy <= o.bottom and o is not w for o in pg.words):
            continue                                  # something is printed between: not a list marker
        pg.words.append(PdfWord("\u2022", x0, x1, w.top, w.bottom, w.base, w.size, w.font, False, False))


def _checkbox_outlines(rounded: list) -> list:
    """Rounded checkbox squares (Chrome draws a native checkbox as two or three nested rounded squares: an outline
    and a white or coloured face): nested ones are one checkbox, checked when a face is filled with a colour that is
    not white or grey (Chrome's checked box is blue with a white tick)."""
    groups: list = []
    for r in sorted(rounded, key=lambda r: -(r[2] - r[0])):
        cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        g = next((g for g in groups if g[0] <= cx <= g[2] and g[1] <= cy <= g[3]), None)
        if g is None:
            groups.append([r[0], r[1], r[2], r[3], False])
            g = groups[-1]
        colour = r[4]
        if colour is not None and not _white(colour) and not _grey(colour):
            g[4] = True
    # real Textract boxes a Chrome checkbox inside its rounded outline, by a varying margin: 8.4 pt for a 9.7 pt outline
    # (clinic form, 32 of 32), 9.6 pt for a 9.8 pt one (hotel folio, 3 of 3); 0.3 pt in from each side fits both
    return [(g[0] + 0.3, g[1] + 0.3, g[2] - 0.3, g[3] - 0.3, g[4]) for g in groups]


def _grey(colour) -> bool:
    v = tuple(colour) if isinstance(colour, (list, tuple)) else (colour,)
    return len(v) == 1 or (len(v) == 3 and max(v) - min(v) <= 0.03)


def _inherited(data: dict, key: str):
    """A form-field entry, from the widget or from its parent fields (a widget that is a kid of its field carries no
    /FT of its own; PyMuPDF writes checkboxes that way)."""
    from pdfminer.pdftypes import resolve1
    seen = 0
    while isinstance(data, dict) and seen < 8:
        if key in data:
            return resolve1(data[key])
        data = resolve1(data.get("Parent"))
        seen += 1
    return None


def _name(v) -> str:
    """A PDF name object (or bytes / str) as plain text without the slash."""
    if v is None:
        return ""
    name = getattr(v, "name", v)
    if isinstance(name, bytes):
        name = name.decode("latin-1")
    return str(name).lstrip("/")
