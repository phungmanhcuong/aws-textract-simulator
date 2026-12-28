"""Textract simulation for PDF: the words come from the PDF's text layer (exact, no OCR) and the structure is inferred
from the page layout; pages without a text layer (scans) go to the caller's OCR function.

Needs pdfplumber (pip install "aws-textract-simulator[pdf]"). Checked against real Amazon Textract output on Word's
PDF exports and on PDFs from another producer: see benchmarks/docx_vs_pdf_textract and tests/test_pdf.py.
"""
from __future__ import annotations

import hashlib
import io
from typing import Callable, Optional

from ...core.emit import _emit
from ...registry import UnsupportedFormatError

NAME = "pdf"
EXTENSIONS = (".pdf",)
RENDER_DPI = 200


def sniff(data: bytes) -> bool:
    return data[:1024].lstrip()[:5] == b"%PDF-"


def _pdfplumber():
    try:
        import pdfplumber
    except ImportError as e:     # pragma: no cover
        raise ImportError('PDF support needs pdfplumber: pip install "aws-textract-simulator[pdf]"') from e
    return pdfplumber


def _png(page, box: Optional[tuple] = None) -> bytes:
    """The page (or a box on it, in points) rendered as PNG bytes."""
    img = page.to_image(resolution=RENDER_DPI).original
    if box is not None:
        k = RENDER_DPI / 72.0
        img = img.crop((int(box[0] * k), int(box[1] * k), int(box[2] * k), int(box[3] * k)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _picture(data: bytes, index: int) -> tuple:
    """(the page as a picture, dots per inch), at the resolution of the scan it holds (100 to 300 dpi)."""
    import pypdfium2
    doc = pypdfium2.PdfDocument(data)
    try:
        page = doc[index]
        sizes = [0.0]
        for obj in page.get_objects(filter=[pypdfium2.raw.FPDF_PAGEOBJ_IMAGE]):
            x0, _, x1, _ = obj.get_bounds()
            if x1 - x0 > 0.3 * page.get_width():
                sizes.append(obj.get_px_size()[0] / (x1 - x0) * 72)
        dpi = min(300.0, max(sizes)) or 200.0
        return page.render(scale=dpi / 72).to_pil(), dpi
    finally:
        doc.close()


def _first_page_blocks(resp: dict) -> list:
    out, started = [], False
    for b in resp.get("Blocks") or []:
        if b.get("BlockType") == "PAGE":
            if started:
                break
            started = True
        if started:
            out.append(dict(b))
    return out


def _splice(resp: dict, ocr: dict, mode: str) -> dict:
    """Put the OCR function's blocks in place of the empty pages of scanned pages."""
    pages, cur = [], None
    for b in resp["Blocks"]:
        if b["BlockType"] == "PAGE":
            cur = []
            pages.append(cur)
        cur.append(b)
    blocks = []
    for i, page_blocks in enumerate(pages):
        if i in ocr:
            page_blocks = _first_page_blocks(ocr[i]) or page_blocks
            for b in page_blocks:
                b.pop("Page", None)
                if mode == "async":
                    b["Page"] = i + 1
        blocks += page_blocks
    resp["Blocks"] = blocks
    return resp


def simulate(data: bytes, feats: set, response: str, confidence: float,
             ocr_images: Optional[Callable[[bytes], dict]] = None) -> dict:
    """Textract-shaped response for the PDF bytes (feats: subset of {"LAYOUT", "TABLES"})."""
    from .. import image
    from .layout import _PdfLayout, ocr_lines
    from .reader import read_page

    pdfplumber = _pdfplumber()
    ocr: dict = {}
    pictures: dict = {}
    import pypdfium2  # installed with pdfplumber (its renderer)
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        fium = pypdfium2.PdfDocument(data)
        try:
            src = [read_page(p, i, fium[i]) for i, p in enumerate(pdf.pages)]
        finally:
            fium.close()
        scans = [pg.idx for pg in src if not pg.words and not pg.checkboxes and pg.has_graphics]
        places: list = [None] * len(src)
        if scans and ocr_images is None:
            if not image.available():
                raise UnsupportedFormatError(
                    f"page(s) {', '.join(str(i + 1) for i in scans)} have no text layer (scanned?): {image.INSTALL}, or send "
                    "the PDF to Textract")
            for i in scans:
                src[i], places[i] = image.scan_page(*_picture(data, i), i)
        for i in scans if ocr_images is not None else ():
            ocr[i] = ocr_images(_png(pdf.pages[i])) or {}
        if ocr_images is not None:
            for pg in src:
                if pg.idx in ocr:
                    continue
                for box in pg.images:
                    if box[2] - box[0] >= 24 and box[3] - box[1] >= 24:
                        pictures.setdefault(pg.idx, []).append((box, ocr_images(_png(pdf.pages[pg.idx], box)) or {}))
    pages = _PdfLayout(src).run()
    for idx, items in pictures.items():
        page = pages[idx]
        for box, resp in items:
            outs = ocr_lines(resp, box)
            page.lines["body"].extend(outs)
            for r in page.recs["body"]:
                if r.kind == "FIGURE" and r.box and abs(r.box[0] - box[0]) < 1 and abs(r.box[1] - box[1]) < 1:
                    r.lines = outs
    seed = hashlib.sha256(data + ",".join(sorted(feats)).encode() + response.encode()).digest()
    resp = image.placed(_emit(pages, feats, response, float(confidence), seed), places)
    return _splice(resp, ocr, response) if ocr else resp
