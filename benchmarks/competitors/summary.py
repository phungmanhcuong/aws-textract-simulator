#!/usr/bin/env python3
"""Summarise results/*.json: each tool against the simulator on the same documents, per measure.

    python benchmarks/competitors/summary.py            # print
    python benchmarks/competitors/summary.py --write    # also write docs/data/competitors.json
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent / "docx_vs_pdf_textract"))
sys.path.insert(0, str(ROOT))

import score  # noqa: E402
from run import STRUCTURE, TOOLS  # noqa: E402

# what each tool reports at all; a measure outside this set is "not provided", not a zero
TABLES = {"cell_f1", "tables_found", "table_shape"}
PROVIDES = {
    "pdfplumber": TABLES, "pdfplumber-text": TABLES, "camelot-lattice": TABLES, "camelot-stream": TABLES,
    "tabula": TABLES, "docx2python": TABLES, "pymupdf": TABLES | {"header_rows"},
    "pymupdf4llm": TABLES | {"header_rows", "heading_recall", "heading_precision", "list_recall"},
    "marker": TABLES | {"header_rows", "heading_recall", "heading_precision", "list_recall"},
    "mammoth": set(STRUCTURE), "docling": set(STRUCTURE), "opendataloader": set(STRUCTURE) - {"header_rows"},
    "unstructured-fast": set(STRUCTURE) - {"header_rows"}, "unstructured-hires": set(STRUCTURE) - {"header_rows"},
}
SETS = {"development (rounds 1-11)": lambda r: r != "round12", "held-out (round 12)": lambda r: r == "round12"}


def load(kind: str) -> dict:
    return {p.name.split(".")[0]: json.loads(p.read_text())["documents"]
            for p in sorted((HERE / "results").glob(f"*.{kind}.json"))}


def provides(tool: str, kind: str) -> set:
    if tool == "unstructured-fast" and kind == "pdf":       # its fast PDF strategy returns no tables
        return {"heading_recall", "heading_precision", "list_recall"}
    return PROVIDES[tool]


def summarise(kind: str) -> dict:
    res = load(kind)
    sim = res.get("simulator", {})
    out = {}
    for tool, docs in res.items():
        if tool == "simulator":
            continue
        entry = {"package": TOOLS[tool][2], "licence": TOOLS[tool][3], "sets": {}}
        for label, keep in SETS.items():
            names = [n for n, r in docs.items() if keep(r["round"]) and n in sim and int(r["round"][5:]) <= 12]
            ok = [n for n in names if "measures" in docs[n]]
            rows = {}
            for k in STRUCTURE:
                if k not in provides(tool, kind):
                    rows[k] = None
                    continue
                # a document the tool failed on counts as 0 for the tool
                a = [sim[n]["measures"][k] for n in names]
                b = [(docs[n]["measures"][k] if n in ok else 0.0) for n in names]
                b = [0.0 if (x is None and y is not None) else x for x, y in zip(b, a)]
                rows[k] = score.compare(a, b, True)
            entry["sets"][label] = {
                "documents": len(names), "failed": len(names) - len(ok),
                "errors": sorted({docs[n]["error"].split(":")[0] for n in names if n not in ok}),
                "median_seconds": round(statistics.median(docs[n]["seconds"] for n in names), 2) if names else None,
                "simulator_median_seconds": round(statistics.median(sim[n]["seconds"] for n in names), 2) if names else None,
                "measures": rows}
        out[tool] = entry
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    data = {kind: summarise(kind) for kind in ("pdf", "docx")}
    for kind, tools in data.items():
        for tool, e in tools.items():
            for label, s in e["sets"].items():
                if not s["documents"]:
                    continue
                print(f"\n{kind} {tool} [{e['licence']}] {label}: {s['documents']} documents, {s['failed']} failed, "
                      f"{s['median_seconds']} s (simulator {s['simulator_median_seconds']} s)")
                for k, v in s["measures"].items():
                    if v:
                        verdict = v["verdict"].replace("PDF route", tool)
                        print(f"   {k:18s} simulator {100 * v['simulator']:5.1f}  {tool} {100 * v['pdf_route']:5.1f}  {verdict}")
    if a.write:
        (ROOT / "docs" / "data").mkdir(parents=True, exist_ok=True)
        (ROOT / "docs" / "data" / "competitors.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    sys.exit(main())
