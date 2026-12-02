#!/usr/bin/env python3
"""Export .docx files to PDF with Apple Pages (another PDF producer for the benchmark), via AppleScript.

    python tools/pages_export.py a.docx [b.docx ...] [--out DIR]

Pages imports the .docx with its own layout engine, so page breaks, list labels and table widths can differ from
Word's PDF of the same file. Files are staged inside Pages' sandbox container to avoid file-access prompts. The first
run asks macOS for permission for your terminal to control Pages: the AppleScript call waits until it is answered.
"""
import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

STAGE = Path.home() / "Library/Containers/com.apple.iWork.Pages/Data/textract-simulator-export"


def export(docx_path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    src = STAGE / docx_path.name
    shutil.copy(docx_path, src)
    staged_pdf = STAGE / (docx_path.stem + ".pdf")
    staged_pdf.unlink(missing_ok=True)
    # AppleScript's `open` fails in Pages 14 ("Connection is invalid"); Launch Services opens the file, then the
    # document is exported by name once Pages has imported it
    subprocess.run(["open", "-a", "Pages", str(src)], check=True, timeout=60)
    name = docx_path.stem
    for _ in range(60):
        r = subprocess.run(["osascript", "-e", 'tell application "Pages" to return name of every document'],
                           capture_output=True, text=True, timeout=30)
        if name in r.stdout:
            break
        time.sleep(1)
    script = f'''
    tell application "Pages"
        set d to first document whose name starts with "{name}"
        export d to POSIX file "{staged_pdf}" as PDF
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
