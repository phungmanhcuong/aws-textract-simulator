"""Command line: textract-simulator FILE [-o OUT.json] [--features LAYOUT,TABLES] [--response async|sync]
                textract-simulator --get-ocr-model    fetch the larger OCR model for bad scans"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import UnsupportedFormatError, analyze_document, paginate, supported_formats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="textract-simulator",
                                 description="Amazon Textract-shaped JSON "
                                             f"(supported: {', '.join(supported_formats())}).")
    ap.add_argument("document", nargs="?", help="input file, e.g. report.docx or report.pdf")
    ap.add_argument("-o", "--output", help="output .json (default: stdout)")
    ap.add_argument("--features", default="LAYOUT,TABLES", help='comma list of LAYOUT,TABLES,FORMS,SIGNATURES; "" for text only')
    ap.add_argument("--ask", action="append", default=[], metavar="QUESTION", help="a question about the document (repeat it)")
    ap.add_argument("--response", choices=("async", "sync"), default="async")
    ap.add_argument("--confidence", default="99.0", help='a number for every block, or "realistic"')
    ap.add_argument("--paginate", action="store_true", help="write a list of 1,000-block GetDocumentAnalysis pages")
    ap.add_argument("--indent", type=int, default=None)
    ap.add_argument("--get-ocr-model", action="store_true",
                    help="download the larger model (76 MB, from RapidOCR's model store) that reads uncertain lines of bad "
                         "scans again; without it only the built-in model is used")
    a = ap.parse_args(argv)
    if a.get_ocr_model:
        return _get_model()
    if a.document is None:
        ap.error("the following arguments are required: document")
    feats = [f.strip() for f in a.features.split(",") if f.strip()] + (["QUERIES"] if a.ask else [])
    try:
        conf = a.confidence if a.confidence == "realistic" else float(a.confidence)
        resp = analyze_document(a.document, feats, a.response, conf, queries=a.ask or None)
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


def _get_model() -> int:
    from .formats import image
    if not image.available():
        sys.stderr.write(f"textract-simulator: {image.INSTALL}\n")
        return 2
    from .formats.image import read
    read._expert()                      # RapidOCR downloads the file and checks its SHA-256
    sys.stdout.write(f"ready: {read._models() / read.SECOND}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
