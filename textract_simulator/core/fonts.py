"""Font metrics used to lay text out the way Microsoft Word does (shared by every text format)."""
from __future__ import annotations

import functools
import unicodedata
from dataclasses import dataclass
from typing import Optional


# ----------------------------------------------------------------------------------------------- fonts
@dataclass(frozen=True)
class _Font:
    size: float
    family: str
    bold: bool = False
    italic: bool = False
    caps: bool = False
    hidden: bool = False


# Character widths (1/1000 em) of the standard Helvetica and Times fonts, ASCII 32..126 (Adobe AFM metrics).
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_HELV_B = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]
_TIMES = [250, 333, 408, 500, 500, 833, 778, 180, 333, 333, 500, 564, 250, 333, 250, 278, 500, 500, 500, 500, 500, 500, 500, 500, 500, 500, 278, 278, 564, 564, 564, 444, 921, 722, 667, 667, 722, 611, 556, 722, 722, 333, 389, 722, 611, 889, 722, 722, 556, 722, 667, 556, 611, 722, 722, 944, 722, 722, 611, 333, 278, 333, 469, 500, 333, 444, 500, 444, 500, 444, 333, 500, 500, 278, 278, 500, 278, 778, 500, 500, 500, 500, 333, 389, 278, 500, 500, 722, 500, 500, 444, 480, 200, 480, 541]
_TIMES_B = [250, 333, 555, 500, 500, 1000, 833, 278, 333, 333, 500, 570, 250, 333, 250, 278, 500, 500, 500, 500, 500, 500, 500, 500, 500, 500, 333, 333, 570, 570, 570, 500, 930, 722, 667, 722, 722, 667, 611, 778, 778, 389, 500, 778, 667, 944, 722, 778, 611, 778, 722, 556, 667, 722, 722, 1000, 722, 722, 667, 333, 278, 333, 581, 500, 333, 500, 556, 444, 556, 444, 333, 500, 556, 278, 333, 556, 278, 833, 556, 500, 556, 556, 444, 389, 333, 556, 500, 722, 500, 500, 444, 394, 220, 394, 520]
# Advance widths of Calibri (1/1000 em, ASCII 32..126, 0 = not measured): mean origin-to-origin distance of each
# character in Microsoft Word's PDF exports of the test documents. Against real Textract line breaks they beat the
# scaled-Helvetica estimate (contract 61 -> 102 of 120 lines, newsletter 45 -> 69 of 78); for Cambria the scaled
# estimate fits better (196 vs 183 of 210), so Cambria keeps it.
_MEASURED = {  # x 0.995: Word breaks lines on slightly narrower widths than it writes to the PDF (fit 92.2 -> 94.8%)
    "calibri": [260, 0, 396, 0, 500, 705, 682, 218, 299, 299, 492, 491, 248, 302, 250, 381, 501, 505, 501, 503, 502, 502, 504, 506, 505, 506, 264, 264, 0, 0, 0, 0, 882, 572, 538, 527, 607, 483, 454, 626, 616, 249, 316, 516, 416, 848, 639, 655, 510, 667, 537, 456, 482, 640, 561, 880, 512, 481, 0, 0, 0, 0, 0, 492, 0, 474, 518, 418, 519, 492, 301, 465, 519, 227, 236, 450, 227, 789, 519, 521, 518, 518, 344, 387, 331, 519, 446, 706, 428, 447, 391, 0, 454, 0, 0],
    "calibri-bold": [237, 0, 0, 0, 498, 718, 697, 0, 306, 0, 0, 0, 255, 303, 265, 422, 500, 501, 502, 500, 500, 500, 500, 499, 498, 500, 273, 0, 0, 0, 0, 0, 0, 601, 557, 524, 624, 484, 455, 630, 626, 265, 326, 539, 419, 867, 654, 671, 528, 678, 558, 469, 491, 646, 584, 899, 0, 515, 0, 0, 0, 0, 0, 0, 0, 490, 532, 415, 532, 498, 314, 470, 532, 244, 0, 477, 244, 807, 532, 532, 532, 529, 352, 396, 343, 533, 470, 738, 456, 471, 0, 0, 0, 0, 0],
    # Aptos (the default font of Word 365): measured in Word's PDF export of a specimen page, x 0.995 like Calibri
    "aptos": [202, 292, 368, 535, 532, 823, 641, 209, 292, 292, 454, 532, 285, 339, 285, 338, 532, 532, 532, 532, 532, 532, 532, 532, 532, 532, 285, 284, 532, 532, 532, 500, 891, 587, 602, 690, 683, 554, 522, 706, 704, 259, 330, 566, 498, 787, 703, 730, 575, 730, 604, 564, 477, 679, 583, 889, 551, 537, 514, 293, 338, 293, 532, 458, 550, 529, 559, 523, 558, 525, 300, 483, 549, 238, 238, 485, 259, 850, 549, 550, 559, 558, 333, 484, 322, 557, 451, 718, 441, 450, 436, 293, 269, 293, 532],
    "aptos-bold": [203, 292, 419, 535, 532, 838, 674, 231, 292, 292, 458, 532, 299, 339, 299, 385, 532, 532, 532, 532, 532, 532, 532, 532, 532, 532, 299, 299, 532, 532, 532, 516, 897, 618, 617, 704, 704, 571, 535, 715, 726, 293, 365, 621, 510, 818, 720, 735, 603, 735, 632, 596, 503, 694, 614, 937, 597, 584, 545, 336, 385, 336, 532, 458, 550, 550, 584, 547, 584, 554, 334, 510, 577, 267, 267, 532, 295, 886, 577, 571, 584, 584, 368, 514, 354, 579, 492, 758, 493, 492, 464, 336, 269, 336, 532],
}
_SERIF = ("times", "cambria", "georgia", "garamond", "book antiqua", "palatino", "constantia", "baskerville",
          "century schoolbook", "bookman", "minion", "serif", "mincho", "songti")
_MONO = ("courier", "consolas", "mono", "menlo", "lucida console", "source code", "monaco")
# Width of a font relative to the Helvetica/Times metric it is measured with, and its single line height in em.
_SCALE = (("arial narrow", 0.82), ("calibri", 0.90), ("aptos", 0.95), ("verdana", 1.17), ("tahoma", 1.02),
          ("segoe", 0.98), ("trebuchet", 0.98), ("century gothic", 1.12), ("cambria", 1.09), ("georgia", 1.10),
          ("garamond", 0.92))
_LINE = (("calibri", 1.22), ("aptos", 1.2174), ("cambria", 1.17), ("segoe", 1.33), ("verdana", 1.22),
         ("tahoma", 1.21), ("georgia", 1.14), ("courier", 1.13), ("consolas", 1.17), ("times", 1.15),
         ("arial", 1.15), ("helvetica", 1.15), ("symbol", 1.262))


@functools.lru_cache(maxsize=256)
def _family(name: str) -> tuple:
    f = (name or "").lower()
    kind = "mono" if any(m in f for m in _MONO) else "serif" if any(s in f for s in _SERIF) else "sans"
    scale = next((v for k, v in _SCALE if k in f), 1.0)
    line = next((v for k, v in _LINE if k in f), 1.17)
    return kind, scale, line


_SPACE = (("cambria", 218), ("calibri", 226), ("aptos", 202))   # space advance in 1/1000 em (Cambria measured in Word's PDF: 0.2184 em)


def _char_w(ch: str, font: _Font) -> float:
    kind, scale, _ = _family(font.family)
    o = ord(ch)
    if 32 <= o < 127:
        f = font.family.lower()
        key = "calibri" if "calibri" in f and "light" not in f else \
            "aptos" if f.strip() == "aptos" else None
        if key:
            v = (_MEASURED[key + "-bold"][o - 32] if font.bold else 0) or _MEASURED[key][o - 32]
            if v:
                return v * font.size / 1000.0
    if ch == " ":
        f = font.family.lower()
        units = next((v for k, v in _SPACE if k in f), None)
        if units is not None:
            return units * font.size / 1000.0
    if kind == "mono":
        units = 600
    else:
        table = (_TIMES_B if font.bold else _TIMES) if kind == "serif" else (_HELV_B if font.bold else _HELV)
        o = ord(ch)
        if 32 <= o < 127:
            units = table[o - 32]
        else:
            base = unicodedata.normalize("NFKD", ch)[:1]
            if base and 32 <= ord(base) < 127:
                units = table[ord(base) - 32]
            elif unicodedata.east_asian_width(ch) in ("W", "F"):
                units = 1000
            else:
                units = 556
    return units * font.size * scale / 1000.0


def _line_h(font: _Font) -> float:
    return font.size * _family(font.family)[2]


# ----------------------------------------------------------------------------------------------- ink boxes
# A real Textract WORD box hugs the ink: its top follows the tallest glyph in the word and its bottom the lowest.
# Values in em relative to the baseline as laid out here, by glyph class (top: T capitals, digits, ascenders and tall
# punctuation; I i/j dot; t; X x-height; P low punctuation only. bottom: B on the baseline; C comma or semicolon;
# D descender). Medians over 6,607 WORDs matched with real Textract output for Word's PDF export of the test documents;
# 2-fold cross-validation by document: mean WORD height error 0.0024 -> 0.0003 and 0.0022 -> 0.0006 of the page.
# Measured for Calibri (sans) and Cambria (serif); other fonts take the values of their kind (not measured). The tests
# hold no Cambria word that is only punctuation or has a comma and no descender: those two values are scaled from
# Calibri.
_TALL = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789bdfhkl'\"!?/\\()[]{}|#$%&@*^")
_LOW_PUNCT = frozenset(".,:;-_")
_DESCENDERS = frozenset("gjpqy()[]{}|Q$@/")
_INK = {"sans": ((0.708, 0.699, 0.651, 0.542, 0.345), (0.023, 0.151, 0.190)),       # Calibri
        "serif": ((0.680, 0.632, 0.561, 0.480, 0.306), (0.092, 0.248, 0.295))}      # Cambria


# The same values for fonts measured on a specimen page each (about 370 real WORD boxes per font, Word's PDF export):
# Arial (and Helvetica, which shares its outlines' metrics), Times New Roman and Aptos.
_INK_FONT = (("arial", ((0.745, 0.734, 0.704, 0.557, 0.343), (0.049, 0.175, 0.235))),
             ("helvetica", ((0.745, 0.734, 0.704, 0.557, 0.343), (0.049, 0.175, 0.235))),
             ("times", ((0.711, 0.700, 0.621, 0.489, 0.280), (0.048, 0.192, 0.253))),
             ("aptos", ((0.693, 0.694, 0.636, 0.533, 0.325), (0.026, 0.157, 0.193))))


def _ink_table(font: _Font) -> tuple:
    f = font.family.lower()
    for name, table in _INK_FONT:
        if name in f and "narrow" not in f:
            return table
    return _INK["serif" if _family(font.family)[0] == "serif" else "sans"]


def _ink(text: str, font: _Font) -> tuple:
    """(height above, depth below) the baseline in points of the box real Textract puts around this WORD."""
    tops, bottoms = _ink_table(font)
    top = 4
    for c in text:
        if c in _TALL or (ord(c) > 127 and unicodedata.category(c)[0] in "LS"):
            top = 0
            break
        top = min(top, 1 if c in "ij" else 2 if c == "t" else 4 if c in _LOW_PUNCT else 3)
    bottom = 2 if any(c in _DESCENDERS for c in text) else 1 if any(c in ",;" for c in text) else 0
    return tops[top] * font.size, bottoms[bottom] * font.size


# Checkbox glyphs, in em: (advance width, left bearing, top above the baseline, width, height) of the box real
# Textract returns, measured against the glyph positions in Word's PDF export (88 of 88 SELECTION_ELEMENTs), then the
# glyph's ascent and descent for the line height. A line holding the glyph is as tall as the largest ascent plus the
# largest descent of its fonts (text: 0.95 em ascent): Word's PDF row pitches, less a 0.5 pt border, at 11 pt were
# 15.36 / 14.88 pt with Calibri text (probe) and 15.12 / 14.76 pt with Cambria text (s2), all four fitted by these
# values. Word prints a plain ☐/☒ character of a text font in Segoe UI Symbol and a content-control checkbox in MS
# Gothic. Other checkbox fonts (Wingdings symbols, legacy form fields) take the Segoe UI Symbol values: not measured.
_CHECKBOX = {"segoe": (0.861, 0.07, 0.72, 0.70, 0.70, 1.082, 0.247),
             "gothic": (1.0, 0.12, 0.74, 0.71, 0.70, 1.038, 0.258),
             # Apple Symbols (Chrome's fallback for U+2610/U+2612 on macOS): boxes of real Textract, 18 of 18
             "apple": (0.83, 0.126, 0.55, 0.525, 0.515, 1.082, 0.247)}
_TEXT_ASCENT = 0.95
_CHECKBOX_FONTS = ("gothic", "mincho", "meiryo", "simsun", "malgun", "ms song")


def _checkbox(font: Optional[_Font]) -> tuple:
    f = font.family.lower() if font is not None else ""
    if "applesymbols" in f.replace(" ", ""):
        return _CHECKBOX["apple"]
    return _CHECKBOX["gothic" if any(k in f for k in _CHECKBOX_FONTS) else "segoe"]
