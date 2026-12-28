#!/usr/bin/env python3
"""Score the reading of scans against their known content: real Textract and this package.

    python benchmarks/scans/score_scans.py dev [real|sim|both] [--write]     one row per quality, then the mean

Measures are those of ../docx_vs_pdf_textract/score.py. Positions are left out: a tilted page has no positions to compare."""
import concurrent.futures as cf
import gzip
import json
import os
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO), str(REPO / "benchmarks/docx_vs_pdf_textract")]
import score as truth_score  # noqa: E402
from qualities import QUALITIES, scan  # noqa: E402
from sets import ROUNDS, SEED, SETS  # noqa: E402

KEYS = ["text_f1", "number_f1", "cell_f1", "table_shape", "header_rows", "heading_recall", "list_recall", "checkbox_state", "field_recall"]
NAMES = ["words", "numbers", "cells", "tables", "headers", "headings", "lists", "boxes", "fields"]


def one(job):
    which, doc, forms, quality, who = job
    rd, name = doc.split("/")
    base = REPO / ROUNDS / rd
    layer = json.loads((base / "truth" / f"{name}.text.json").read_text())
    truth = json.loads((base / "truth" / f"{name}.truth.json").read_text())
    t0 = time.time()
    if who == "real":
        out = json.loads(gzip.decompress((HERE / "real" / which / f"{name}.{quality}.json.gz").read_bytes()))
    else:
        from textract_simulator import analyze_document
        data = scan((base / "pdf" / f"{name}.pdf").read_bytes(), 0, quality, SEED[which])
        t0 = time.time()
        out = analyze_document(data, ["LAYOUT", "TABLES"] + (["FORMS"] if forms else []), response="sync")
    took = time.time() - t0
    m = truth_score.measure(truth_score.without_forms(out), layer, truth)
    if forms:
        m.update(truth_score.form_measures(out, truth))
    return who, quality, name, {k: m.get(k) for k in KEYS}, took


def table(rows, who):
    print(f"\n{who}".ljust(15) + "".join(n.rjust(10) for n in NAMES) + "   seconds")
    for q in [*QUALITIES, "ALL"]:
        mine = [r for r in rows if r[0] == who and q in (r[1], "ALL")]
        cols = []
        for k in KEYS:
            v = [r[3][k] for r in mine if r[3][k] is not None]
            cols.append(f"{100 * statistics.fmean(v):10.1f}" if v else "         -")
        print(q.ljust(14) + "".join(cols) + f"{statistics.fmean(r[4] for r in mine):10.1f}")


def main(which, who="both", workers=6):
    jobs = [(which, d, f, q, w) for w in (("real", "sim") if who == "both" else (who,)) for q in QUALITIES for d, f in SETS[which].items()]
    with cf.ProcessPoolExecutor(workers) as pool:
        return list(pool.map(one, jobs))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    rows = main(args[0], args[1] if len(args) > 1 else "both", int(os.environ.get("WORKERS", "6")))
    for w in dict.fromkeys(r[0] for r in rows):
        table(rows, w)
