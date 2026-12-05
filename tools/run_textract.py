#!/usr/bin/env python3
"""Collect REAL Amazon Textract ground truth: AnalyzeDocument (FeatureTypes LAYOUT + TABLES) on every page of each PDF,
one synchronous call per page through the AWS CLI. Saves <out>/<stem>.p<N>.json and skips pages already saved.

    python tools/run_textract.py my.pdf [more.pdf ...] [--out tests/fixtures/docx/real/sync] [--profile P] [--region R]

Uses your AWS CLI credentials (profile and region from the options or the usual AWS environment/config). Each page is
one billed AnalyzeDocument call (Tables + Layout pricing). Needs PyMuPDF to split the PDF.
"""
import argparse
import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--out", default="tests/fixtures/docx/real/sync")
    ap.add_argument("--profile")
    ap.add_argument("--region")
    ap.add_argument("--features", default="LAYOUT,TABLES", help="comma list of FeatureTypes, e.g. FORMS,TABLES,LAYOUT")
    a = ap.parse_args()
    features = [f.strip().upper() for f in a.features.split(",") if f.strip()]
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = ["aws", "textract", "analyze-document"]
    if a.profile:
        base += ["--profile", a.profile]
    if a.region:
        base += ["--region", a.region]
    calls = 0
    with tempfile.TemporaryDirectory() as tmp:
        for pdf in a.pdfs:
            stem = Path(pdf).stem
            with pymupdf.open(pdf) as doc:
                for i in range(len(doc)):
                    out = out_dir / f"{stem}.p{i + 1}.json"
                    if out.exists():
                        continue
                    one = pymupdf.open()
                    one.insert_pdf(doc, from_page=i, to_page=i)
                    req = Path(tmp) / "request.json"
                    req.write_text(json.dumps({"Document": {"Bytes": base64.b64encode(one.tobytes()).decode()},
                                               "FeatureTypes": features}))
                    r = subprocess.run(base + ["--cli-input-json", f"file://{req}"], capture_output=True, text=True)
                    calls += 1
                    if r.returncode != 0:
                        print(f"FAIL {stem} p{i + 1}: {r.stderr.strip()[:300]}")
                        continue
                    resp = json.loads(r.stdout)
                    out.write_text(json.dumps(resp, separators=(",", ":"), ensure_ascii=False))
                    print(f"ok {stem} p{i + 1}: {len(resp['Blocks'])} blocks")
    print(f"AnalyzeDocument calls: {calls}")


if __name__ == "__main__":
    sys.exit(main())
