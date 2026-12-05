#!/usr/bin/env python3
"""Per font, the WORD ink-box values (tops by glyph class, bottoms) that make the .docx simulator's boxes meet real
Textract's on the specimen pages, and how well the boxes agree with the values now in core/fonts.py.

    python tools/fit_ink.py

The specimen documents, their Word PDFs and the real responses are in tests/fixtures/fonts. No AWS call. To add a
font: write a specimen .docx in it, export it with tools/word_export.py, collect the real response with
tools/run_textract.py, run this, and put the "fitted" line into _INK_FONT.
"""
import collections
import json
import statistics
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "fonts"
sys.path.insert(0, str(ROOT))

from textract_simulator import analyze_document  # noqa: E402
from textract_simulator.core.fonts import _DESCENDERS, _LOW_PUNCT, _TALL, _Font, _ink_table  # noqa: E402

FONTS = (("arial", "Arial"), ("times_new_roman", "Times New Roman"), ("aptos", "Aptos"))
SIZE, W, H = 11, 612, 792


def classes(text: str) -> tuple:
    top = 4
    for c in text:
        if c in _TALL or (ord(c) > 127 and unicodedata.category(c)[0] in "LS"):
            top = 0
            break
        top = min(top, 1 if c in "ij" else 2 if c == "t" else 4 if c in _LOW_PUNCT else 3)
    bottom = 2 if any(c in _DESCENDERS for c in text) else 1 if any(c in ",;" for c in text) else 0
    return top, bottom


def iou(a: dict, b: dict) -> float:
    ix = max(0, min(a["Left"] + a["Width"], b["Left"] + b["Width"]) - max(a["Left"], b["Left"]))
    iy = max(0, min(a["Top"] + a["Height"], b["Top"] + b["Height"]) - max(a["Top"], b["Top"]))
    union = a["Width"] * a["Height"] + b["Width"] * b["Height"] - ix * iy
    return ix * iy / union if union else 0.0


def main():
    for font, family in FONTS:
        sim = analyze_document(FIX / f"specimen_{font}.docx", response="sync")
        real = json.loads((FIX / f"specimen_{font}.p1.json").read_text())
        real_words = [b for b in real["Blocks"] if b["BlockType"] == "WORD"]
        d_top, d_bottom, used, ious = collections.defaultdict(list), collections.defaultdict(list), set(), []
        for s in (b for b in sim["Blocks"] if b["BlockType"] == "WORD"):
            g = s["Geometry"]["BoundingBox"]
            cand = [(abs(r["Geometry"]["BoundingBox"]["Left"] - g["Left"]) * W
                     + abs(r["Geometry"]["BoundingBox"]["Top"] - g["Top"]) * H, i)
                    for i, r in enumerate(real_words) if r["Text"] == s["Text"] and i not in used]
            if not cand or min(cand)[0] > 8:
                continue
            i = min(cand)[1]
            used.add(i)
            r = real_words[i]["Geometry"]["BoundingBox"]
            top, bottom = classes(s["Text"])
            d_top[top].append((g["Top"] - r["Top"]) * H / SIZE)
            d_bottom[bottom].append(((r["Top"] + r["Height"]) - (g["Top"] + g["Height"])) * H / SIZE)
            ious.append(iou(g, r))
        tops0, bottoms0 = _ink_table(_Font(SIZE, family))
        tops = [round(tops0[k] + statistics.median(d_top[k]), 3) if d_top[k] else tops0[k] for k in range(5)]
        bottoms = [round(bottoms0[k] + statistics.median(d_bottom[k]), 3) if d_bottom[k] else bottoms0[k]
                   for k in range(3)]
        err = statistics.mean(abs(v) * SIZE for k in d_top for v in d_top[k])
        print(f"{family:16s} words matched {len(ious)}/{len(real_words)}  IoU>=0.75 "
              f"{100 * sum(v >= 0.75 for v in ious) / max(len(ious), 1):.1f}%  mean |top error| {err:.2f} pt")
        print(f"   fitted: (({', '.join(f'{v:.3f}' for v in tops)}), ({', '.join(f'{v:.3f}' for v in bottoms)}))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
