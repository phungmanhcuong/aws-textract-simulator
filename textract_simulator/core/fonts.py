"""Font metrics used to lay text out the way Microsoft Word does (shared by every text format)."""
from __future__ import annotations

import functools
import unicodedata
from dataclasses import dataclass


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
_TIMES_B = [250, 333, 555, 500, 500, 1000, 833, 278, 333, 333, 500, 570, 250, 333, 250, 278, 500, 500, 500, 500, 500, 500, 500, 500, 500, 500, 333, 333, 570, 570, 570, 500, 930, 722, 667, 722, 722, 667, 611, 778, 778, 389, 500, 778, 667, 944, 722, 722, 667, 556, 667, 722, 722, 1000, 722, 722, 667, 333, 278, 333, 581, 500, 333, 500, 556, 444, 556, 444, 333, 500, 556, 278, 333, 556, 278, 833, 556, 500, 556, 556, 444, 389, 333, 556, 500, 722, 500, 500, 444, 394, 220, 394, 520]
# Advance widths of Calibri (1/1000 em, ASCII 32..126, 0 = not measured): mean origin-to-origin distance of each
# character in Microsoft Word's PDF exports of the test documents. Against real Textract line breaks they beat the
# scaled-Helvetica estimate (contract 61 -> 102 of 120 lines, newsletter 45 -> 69 of 78); for Cambria the scaled
# estimate fits better (196 vs 183 of 210), so Cambria keeps it.
_MEASURED = {  # x 0.995: Word breaks lines on slightly narrower widths than it writes to the PDF (fit 92.2 -> 94.8%)
    "calibri": [260, 0, 396, 0, 500, 705, 682, 218, 299, 299, 492, 491, 248, 302, 250, 381, 501, 505, 501, 503, 502, 502, 504, 506, 505, 506, 264, 264, 0, 0, 0, 0, 882, 572, 538, 527, 607, 483, 454, 626, 616, 249, 316, 516, 416, 848, 639, 655, 510, 667, 537, 456, 482, 640, 561, 880, 512, 481, 0, 0, 0, 0, 0, 492, 0, 474, 518, 418, 519, 492, 301, 465, 519, 227, 236, 450, 227, 789, 519, 521, 518, 518, 344, 387, 331, 519, 446, 706, 428, 447, 391, 0, 454, 0, 0],
    "calibri-bold": [237, 0, 0, 0, 498, 718, 697, 0, 306, 0, 0, 0, 255, 303, 265, 422, 500, 501, 502, 500, 500, 500, 500, 499, 498, 500, 273, 0, 0, 0, 0, 0, 0, 601, 557, 524, 624, 484, 455, 630, 626, 265, 326, 539, 419, 867, 654, 671, 528, 678, 558, 469, 491, 646, 584, 899, 0, 515, 0, 0, 0, 0, 0, 0, 0, 490, 532, 415, 532, 498, 314, 470, 532, 244, 0, 477, 244, 807, 532, 532, 532, 529, 352, 396, 343, 533, 470, 738, 456, 471, 0, 0, 0, 0, 0],
}
_SERIF = ("times", "cambria", "georgia", "garamond", "book antiqua", "palatino", "constantia", "baskerville",
          "century schoolbook", "bookman", "minion", "serif", "mincho", "songti")
_MONO = ("courier", "consolas", "mono", "menlo", "lucida console", "source code", "monaco")
# Width of a font relative to the Helvetica/Times metric it is measured with, and its single line height in em.
_SCALE = (("arial narrow", 0.82), ("calibri", 0.90), ("aptos", 0.95), ("verdana", 1.17), ("tahoma", 1.02),
          ("segoe", 0.98), ("trebuchet", 0.98), ("century gothic", 1.12), ("cambria", 1.09), ("georgia", 1.10),
          ("garamond", 0.92))
_LINE = (("calibri", 1.22), ("aptos", 1.21), ("cambria", 1.17), ("segoe", 1.33), ("verdana", 1.22),
         ("tahoma", 1.21), ("georgia", 1.14), ("courier", 1.13), ("consolas", 1.17), ("times", 1.15),
         ("arial", 1.15), ("helvetica", 1.15), ("symbol", 1.262))


@functools.lru_cache(maxsize=256)
def _family(name: str) -> tuple:
    f = (name or "").lower()
    kind = "mono" if any(m in f for m in _MONO) else "serif" if any(s in f for s in _SERIF) else "sans"
    scale = next((v for k, v in _SCALE if k in f), 1.0)
    line = next((v for k, v in _LINE if k in f), 1.17)
    return kind, scale, line


_SPACE = (("cambria", 218), ("calibri", 226))   # space advance in 1/1000 em (Cambria measured in Word's PDF: 0.2184 em)


def _char_w(ch: str, font: _Font) -> float:
    kind, scale, _ = _family(font.family)
    o = ord(ch)
    if 32 <= o < 127:
        f = font.family.lower()
        key = "calibri" if "calibri" in f and "light" not in f else None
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
