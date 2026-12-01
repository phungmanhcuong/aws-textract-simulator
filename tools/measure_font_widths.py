#!/usr/bin/env python3
"""Measure the character advance widths Microsoft Word used, from its PDF exports (the source of the Calibri table in
textract_simulator/core/fonts.py, before its fitted 0.995 factor).

    python tools/measure_font_widths.py tests/fixtures/docx/pdf/*.pdf [--font calibri]

Prints, per font face, the mean origin-to-origin distance of each ASCII character in 1/1000 em (0 = seen fewer than
twice). Needs PyMuPDF.
"""
import argparse
import collections
import statistics
import sys

import pymupdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--font", help="only faces whose name contains this (case-insensitive)")
    a = ap.parse_args()
    adv = collections.defaultdict(lambda: collections.defaultdict(list))
    for f in a.pdfs:
        with pymupdf.open(f) as d:
            for page in d:
                for block in page.get_text("rawdict")["blocks"]:
                    for line in block.get("lines", []):
                        if line["dir"] != (1.0, 0.0):
                            continue
                        for span in line["spans"]:
                            face = span["font"].split("+")[-1].lower()
                            for c1, c2 in zip(span["chars"], span["chars"][1:]):
                                if 32 <= ord(c1["c"]) < 127:
                                    w = (c2["origin"][0] - c1["origin"][0]) / span["size"] * 1000
                                    if 0 < w < 2000:
                                        adv[face][c1["c"]].append(w)
    for face in sorted(adv):
        if a.font and a.font.lower() not in face:
            continue
        row = [round(statistics.mean(adv[face][chr(c)])) if len(adv[face].get(chr(c), [])) >= 2 else 0
               for c in range(32, 127)]
        print(f'"{face}": {row},  # {sum(1 for v in row if v)} characters measured')


if __name__ == "__main__":
    sys.exit(main())
