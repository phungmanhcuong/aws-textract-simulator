"""Command line: textract-simulator FILE [-o OUT.json] [--features LAYOUT,TABLES] [--response async|sync]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import UnsupportedFormatError, analyze_document, paginate, supported_formats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="textract-simulator",
                                 description="Amazon Textract-shaped JSON for formats Textract does not accept "
                                             f"(supported: {', '.join(supported_formats())}).")
    ap.add_argument("document", help="input file, e.g. report.docx")
    ap.add_argument("-o", "--output", help="output .json (default: stdout)")
    ap.add_argument("--features", default="LAYOUT,TABLES", help='comma list of LAYOUT,TABLES; "" for text only')
    ap.add_argument("--response", choices=("async", "sync"), default="async")
    ap.add_argument("--confidence", type=float, default=99.0)
    ap.add_argument("--paginate", action="store_true", help="write a list of 1,000-block GetDocumentAnalysis pages")
    ap.add_argument("--indent", type=int, default=None)
    a = ap.parse_args(argv)
    feats = [f.strip() for f in a.features.split(",") if f.strip()]
    try:
        resp = analyze_document(a.document, feats, a.response, a.confidence)
    except (UnsupportedFormatError, ValueError) as e:
        sys.stderr.write(f"textract-simulator: {e}\n")
        return 2
    out = paginate(resp) if a.paginate else resp
    text = json.dumps(out, indent=a.indent, ensure_ascii=False)
    if a.output:
        Path(a.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
