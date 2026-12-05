#!/usr/bin/env python3
"""Fit the per-block Confidence model to the REAL Textract responses in this repository and write it to
textract_simulator/core/confidence_data.py; with --check, split the documents in two halves and report how far the
quantiles fitted on one half are from the other half's (no AWS call).

    python tools/fit_confidence.py [--check]
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POINTS = [0, 1, 2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98, 99, 100]


def documents() -> dict:
    """{document: {block type: [confidence, ...]}} over every real page response in the repository."""
    files = list((ROOT / "tests/fixtures/docx/real/sync").glob("*.p*.json"))
    files += list((ROOT / "benchmarks/docx_vs_pdf_textract").glob("round*/real/*.p*.json"))
    files += list((ROOT / "benchmarks/forms/seed").glob("*/*.p*.json"))
    out: dict = {}
    for f in sorted(files):
        doc = out.setdefault(f"{f.parent.parent.name}/{f.name.rsplit('.p', 1)[0]}", collections.defaultdict(list))
        for b in json.loads(f.read_text())["Blocks"]:
            if "Confidence" in b and not (b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["VALUE"]):
                doc[b["BlockType"]].append(b["Confidence"])
    return out


def quantiles(values: list) -> list:
    v = sorted(values)
    return [round(v[round(p / 100 * (len(v) - 1))], 2) for p in POINTS]


def fit(docs: list) -> dict:
    pooled = collections.defaultdict(list)
    for d in docs:
        for k, v in d.items():
            pooled[k] += v
    return {k: quantiles(v) for k, v in sorted(pooled.items()) if len(v) >= 10}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    docs = documents()
    names = sorted(docs)
    if a.check:
        halves = [fit([docs[n] for n in names[0::2]]), fit([docs[n] for n in names[1::2]])]
        mid = [POINTS.index(p) for p in (10, 50, 90)]
        print(f"{'block type':24s}  p10 A / B      p50 A / B      p90 A / B   (two halves of {len(names)} documents)")
        for k in halves[0]:
            if k in halves[1]:
                print(f"{k:24s} " + "  ".join(f"{halves[0][k][i]:6.2f}/{halves[1][k][i]:6.2f}" for i in mid))
        return 0
    model = fit([docs[n] for n in names])
    lines = ['"""Confidence quantiles per block type, fitted by tools/fit_confidence.py on the real Textract responses in',
             f'this repository ({len(names)} documents). POINTS are percentiles; a value is drawn between them."""',
             f"POINTS = {POINTS}", "QUANTILES = {"]
    lines += [f'    "{k}": {v},' for k, v in model.items()]
    lines += ["}", ""]
    (ROOT / "textract_simulator/core/confidence_data.py").write_text("\n".join(lines))
    print(f"wrote confidence_data.py: {len(model)} block types from {len(names)} documents")
    return 0


if __name__ == "__main__":
    sys.exit(main())
