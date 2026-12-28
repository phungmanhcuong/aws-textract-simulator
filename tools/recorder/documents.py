"""The invented documents the recorded calls send: small, made on the fly, the same bytes every time.
Needs reportlab, pypdf and Pillow. Every name, number and address in them is made up."""
from __future__ import annotations

import functools
import io
import struct
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _canvas(size=(612, 792), **kw):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    return buf, canvas.Canvas(buf, pagesize=size, invariant=1, pageCompression=0, **kw)


def _page(c, title: str, top: float = 792):
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, top - 72, title)
    c.setFont("Helvetica", 11)
    c.drawString(72, top - 100, "Order number: 48213")
    c.drawString(72, top - 118, "Customer: Harbor Lane Bakery")
    for r, row in enumerate((("Item", "Qty", "Price"), ("Flour", "12", "18.50"), ("Yeast", "4", "6.25"))):
        for k, text in enumerate(row):
            c.rect(72 + 120 * k, top - 170 - 20 * r, 120, 20)
            c.drawString(78 + 120 * k, top - 164 - 20 * r, text)
    c.showPage()


def pdf(pages: int = 1, size=(612, 792), **kw) -> bytes:
    buf, c = _canvas(size, **kw)
    for i in range(pages):
        _page(c, f"Delivery note {i + 1}", size[1])
    c.save()
    return buf.getvalue()


def blank_pdf() -> bytes:
    buf, c = _canvas()
    c.showPage()
    c.save()
    return buf.getvalue()


def locked_pdf(user: str) -> bytes:
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    w.append(PdfReader(io.BytesIO(pdf())))
    w.encrypt(user_password=user, owner_password="owner", algorithm="RC4-128")
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def padded_pdf(size: int) -> bytes:
    """A readable one-page PDF of this many bytes (a comment before the end fills it up)."""
    data = pdf()
    head, tail = data[:9], data[9:]          # after "%PDF-1.x\n": readers search the xref from the end
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, StreamObject
    w = PdfWriter()
    w.append(PdfReader(io.BytesIO(data)))
    filler = StreamObject()
    filler._data = b"0" * (size - len(head) - len(tail) - 600)
    w._root_object[NameObject("/Filler")] = w._add_object(filler)
    out = io.BytesIO()
    w.write(out)
    data = out.getvalue()
    return data + b"\n" * (size - len(data))


def picture(fmt: str = "PNG", size=(850, 1100), pages: int = 1, text: bool = True) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    ims = []
    for i in range(pages):
        im = Image.new("RGB", size, "white")
        if text:
            d = ImageDraw.Draw(im)
            f = ImageFont.load_default(28)
            d.text((80, 80), f"Delivery note {i + 1}", fill="black", font=f)
            d.text((80, 140), "Order number: 48213", fill="black", font=f)
        ims.append(im)
    buf = io.BytesIO()
    more = {"save_all": True, "append_images": ims[1:]} if pages > 1 else {}
    ims[0].save(buf, fmt, **more)
    return buf.getvalue()


def wide_png(w: int, h: int) -> bytes:
    """A white grey-scale PNG of any size, without holding it in memory."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    comp = zlib.compressobj(9)
    body = b"".join(comp.compress(b"\0" + b"\xff" * w) for _ in range(h)) + comp.flush()
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + \
        chunk(b"IDAT", body) + chunk(b"IEND", b"")


MB = 1024 * 1024
DOCUMENTS = {
    "one": lambda: pdf(1),
    "two": lambda: pdf(2),
    "blank": blank_pdf,
    "docx": lambda: (REPO / "examples/invoice.docx").read_bytes(),
    "invoice": lambda: (REPO / "tests/fixtures/docx/pdf/invoice.pdf").read_bytes(),
    "invoice_docx": lambda: (REPO / "tests/fixtures/docx/documents/invoice.docx").read_bytes(),
    "garbage": lambda: b"not a document at all",
    "empty": lambda: b"",
    "pdf_header_only": lambda: b"%PDF-1.7\nnothing else here",
    "pdf_cut": lambda: pdf(1)[:900],
    "pdf_locked": lambda: locked_pdf("secret"),
    "pdf_owner_locked": lambda: locked_pdf(""),
    "pdf_10mb": lambda: padded_pdf(10 * MB),
    "pdf_10mb_plus": lambda: padded_pdf(10 * MB + 1),
    "pdf_40in": lambda: pdf(1, (2880, 2880)),
    "pdf_41in": lambda: pdf(1, (2952, 2952)),
    "pdf_126in": lambda: pdf(1, (9072, 9072)),
    "png": lambda: picture("PNG"),
    "jpeg": lambda: picture("JPEG"),
    "tiff": lambda: picture("TIFF"),
    "tiff_two": lambda: picture("TIFF", pages=2),
    "gif": lambda: picture("GIF"),
    "bmp": lambda: picture("BMP"),
    "png_blank": lambda: picture("PNG", text=False),
    "png_tiny": lambda: wide_png(10, 10),
    "png_49px": lambda: wide_png(49, 49),
    "png_10000": lambda: wide_png(10000, 60),
    "png_10001": lambda: wide_png(10001, 60),
    "png_cut": lambda: picture("PNG")[:400],
}


@functools.lru_cache(maxsize=None)
def document(name: str) -> bytes:
    return DOCUMENTS[name]()
