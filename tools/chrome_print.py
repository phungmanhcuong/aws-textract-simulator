#!/usr/bin/env python3
"""Print HTML files to PDF with headless Google Chrome (a third PDF producer for the benchmark).

    python tools/chrome_print.py a.html [b.html ...] [--out DIR]

Chrome's own header and footer (date, title, URL) are turned off, so a page shows only the document; page size and
margins come from the document's CSS @page rule. A throw-away profile is used, so the user's Chrome is not touched.
Note: do not run this while another tool drives the user's Chrome by AppleScript: AppleScript can bind to the
short-lived headless instance.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def print_pdf(html: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = out_dir / (html.stem + ".pdf")
    profile = Path(tempfile.mkdtemp(prefix="chrome-print-"))
    try:
        subprocess.run([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", f"--user-data-dir={profile}", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf}", html.resolve().as_uri()],
                       check=True, timeout=120, capture_output=True)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if not pdf.exists():
        raise RuntimeError(f"Chrome wrote no PDF for {html}")
    return pdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html", nargs="+")
    ap.add_argument("--out", default="pdf")
    a = ap.parse_args()
    for h in a.html:
        print("->", print_pdf(Path(h), Path(a.out)))


if __name__ == "__main__":
    sys.exit(main())
