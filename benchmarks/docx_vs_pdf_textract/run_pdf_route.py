#!/usr/bin/env python3
"""Run the PDF route for the benchmark documents and time it.

    python benchmarks/docx_vs_pdf_textract/run_pdf_route.py round2 export              # Word: documents/ -> pdf/
    python benchmarks/docx_vs_pdf_textract/run_pdf_route.py round2 textract [--profile P] [--region R]   # -> real/

export: Microsoft Word for Mac exports each .docx to PDF (tools/word_export.py, tracked changes accepted).
textract: real Amazon Textract AnalyzeDocument (FeatureTypes LAYOUT + TABLES) on every PDF in pdf/ (Word's exports and
documents made straight as PDF), one synchronous call per page through the AWS CLI (tools/run_textract.py); billed per
page. Wall times go to round<N>/timings.json.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("round", help="round folder name, e.g. round2")
    ap.add_argument("step", choices=("export", "textract"))
    ap.add_argument("--profile")
    ap.add_argument("--region")
    a = ap.parse_args()
    rd = HERE / a.round
    tf = rd / "timings.json"
    timings = json.loads(tf.read_text()) if tf.exists() else {}
    docs = sorted((rd / "documents").glob("*.docx"))
    per = {}
    if a.step == "export":
        from word_export import export
        for d in docs:
            t0 = time.perf_counter()
            export(d, rd / "pdf")
            per[d.stem] = round(time.perf_counter() - t0, 2)
            print(f"{d.stem}: {per[d.stem]} s")
        timings["word_export"] = per
    else:
        import pymupdf
        pages = 0
        for pdf in sorted((rd / "pdf").glob("*.pdf")):
            with pymupdf.open(pdf) as p:
                pages += len(p)
            cmd = [sys.executable, str(ROOT / "tools" / "run_textract.py"), str(pdf), "--out", str(rd / "real")]
            cmd += ["--profile", a.profile] if a.profile else []
            cmd += ["--region", a.region] if a.region else []
            t0 = time.perf_counter()
            r = subprocess.run(cmd, capture_output=True, text=True)
            per[pdf.stem] = round(time.perf_counter() - t0, 2)
            last = (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1]
            print(f"{pdf.stem}: {per[pdf.stem]} s; {last}")
            fails = [line for line in r.stdout.splitlines() if line.startswith("FAIL")]
            if fails:
                print("   " + "\n   ".join(fails))
        timings["textract"] = per
        timings["textract_pages"] = pages
    tf.write_text(json.dumps(timings, indent=1))


if __name__ == "__main__":
    sys.exit(main())
