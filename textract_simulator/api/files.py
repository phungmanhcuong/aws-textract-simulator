"""Which kind of file a document is, and whether Textract would read it: known before any text is read."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass

MB = 1024 * 1024
SYNC_BYTES, JOB_BYTES, JOB_PAGES, PDF_POINTS = 10 * MB, 500 * MB, 3000, 9000


@dataclass(frozen=True)
class File:
    kind: str                   # "pdf", "png", "jpeg", "tiff", or "" for anything Textract does not read
    pages: int = 1
    problem: str = ""           # "", "broken", "locked"


def look(data: bytes) -> File:
    if data[:5] == b"%PDF-":
        return _pdf(data)
    if data[:4] == b"\x89PNG":
        return File("png", 1, _picture_problem(data))
    if data[:3] == b"\xff\xd8\xff":
        return File("jpeg", 1, _picture_problem(data))
    if data[:4] in (b"II*\0", b"MM\0*"):
        return File("tiff", _tiff_pages(data), _picture_problem(data))
    return File("")


def _picture_problem(data: bytes) -> str:
    """ "broken" for a picture that is cut off or damaged (known only with Pillow)."""
    try:
        from PIL import Image
    except ImportError:
        return ""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
    except Exception:  # noqa: BLE001  (whatever stops the reader)
        return "broken"
    return ""


def _tiff_pages(data: bytes) -> int:
    """Count the image directories of a TIFF."""
    order = "little" if data[:2] == b"II" else "big"
    at, seen = int.from_bytes(data[4:8], order), set()
    while at and at not in seen and at + 2 <= len(data):
        seen.add(at)
        end = at + 2 + 12 * int.from_bytes(data[at:at + 2], order)
        at = int.from_bytes(data[end:end + 4], order)
    return max(len(seen), 1)


def _pdf(data: bytes) -> File:
    """With pdfplumber: opened and counted (compressed object streams too). Without: the page tree is searched."""
    try:
        import pdfplumber
    except ImportError:
        counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", data)]
        return File("pdf", max(counts) if counts else len(re.findall(rb"/Type\s*/Page\b", data)))
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = len(pdf.pages)
            large = any(max(p.width, p.height) > PDF_POINTS for p in pdf.pages)
    except Exception as e:  # noqa: BLE001  (whatever stops the reader: the file is locked or broken)
        locked = "Password" in f"{type(e).__name__} {e!r} {e.__cause__!r} {e.__context__!r}"
        return File("pdf", 0, "locked" if locked else "broken")
    return File("pdf", pages, "broken" if large or not pages else "")
