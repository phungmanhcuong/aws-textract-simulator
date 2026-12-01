#!/usr/bin/env python3
"""Export .docx files to PDF with Microsoft Word for Mac (the PDF real Textract should read), via AppleScript.

    python tools/word_export.py a.docx [b.docx ...] [--out DIR]

Tracked changes are accepted first, so the PDF shows the final text (Word otherwise prints change balloons that
shrink the page). Files are staged inside Word's sandbox container to avoid file-access prompts. The first run asks
macOS for permission for your terminal to control Microsoft Word: the AppleScript call waits until it is answered.
"""
import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

STAGE = Path.home() / "Library/Containers/com.microsoft.Word/Data/textract-simulator-export"


def export(docx_path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    src = STAGE / docx_path.name
    shutil.copy(docx_path, src)
    staged_pdf = STAGE / (docx_path.stem + ".pdf")
    script = f'''
    tell application "Microsoft Word"
        open POSIX file "{src}"
        set d to active document
        accept all revisions d
        save as d file name "{staged_pdf}" file format format PDF
        close d saving no
    end tell'''
    subprocess.run(["osascript", "-e", script], check=True, timeout=300, capture_output=True)
    for _ in range(60):
        if staged_pdf.exists():
            break
        time.sleep(1)
    pdf = out_dir / staged_pdf.name
    shutil.copy(staged_pdf, pdf)
    return pdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("docx", nargs="+")
    ap.add_argument("--out", default="pdf")
    a = ap.parse_args()
    for d in a.docx:
        print("->", export(Path(d), Path(a.out)))


if __name__ == "__main__":
    sys.exit(main())
