"""Which document formats the simulator stands in for, and how a document's format is recognised.

A format simulator is a function simulate(data, feats, response, confidence, ocr_images) -> dict that returns the
response Amazon Textract would give for the document as printed. PDF is simulated from its text layer (pages without
one go to the OCR function); images (PNG, JPEG, TIFF) are refused: send those to Textract.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

TEXTRACT_NATIVE = (".png", ".jpg", ".jpeg", ".tif", ".tiff")


class UnsupportedFormatError(ValueError):
    """The document's format has no simulator (an image, which Textract reads natively), or a PDF page has no text
    layer and no OCR function was given."""


@dataclass(frozen=True)
class FormatSimulator:
    name: str                                   # short id, e.g. "docx"
    extensions: tuple                           # file extensions, lower case, with the dot
    simulate: Callable                          # (data, feats, response, confidence, ocr_images) -> dict
    sniff: Optional[Callable] = None            # (data) -> bool, to recognise bytes without a file name
    validation: str = ""                        # one line: how it was checked against real Textract output


_BY_NAME: dict = {}
_BY_EXT: dict = {}


def register_format(sim: FormatSimulator) -> None:
    """Add (or replace) a format simulator."""
    _BY_NAME[sim.name] = sim
    for ext in sim.extensions:
        _BY_EXT[ext.lower()] = sim


def supported_formats() -> dict:
    """{name: (extensions, validation note)} of every registered format."""
    return {s.name: (s.extensions, s.validation) for s in _BY_NAME.values()}


def get_format(name: str) -> FormatSimulator:
    key = name.lower().lstrip(".")
    sim = _BY_NAME.get(key) or _BY_EXT.get("." + key)
    if sim is None:
        raise UnsupportedFormatError(f"no simulator for format {name!r}; registered: {sorted(_BY_NAME)}")
    return sim


def detect_format(data: bytes, filename: Optional[str] = None) -> FormatSimulator:
    """The simulator for a document, from its file name if given, else from its bytes."""
    if filename:
        ext = Path(filename).suffix.lower()
        if ext in TEXTRACT_NATIVE:
            raise UnsupportedFormatError(f"{ext} is read natively by Amazon Textract: send it to Textract")
        if ext in _BY_EXT:
            return _BY_EXT[ext]
    for sim in _BY_NAME.values():
        if sim.sniff is not None and sim.sniff(data):
            return sim
    if data[:4] in (b"\x89PNG", b"II*\x00", b"MM\x00*") or data[:3] == b"\xff\xd8\xff":
        raise UnsupportedFormatError("this is a PNG/JPEG/TIFF image, which Amazon Textract reads natively")
    raise UnsupportedFormatError(f"unrecognised document format; registered: {sorted(_BY_NAME)}")


def _register_builtin() -> None:
    from .formats import docx as _docx
    from .formats import html as _html
    from .formats import pdf as _pdf
    register_format(FormatSimulator(
        _docx.NAME, _docx.EXTENSIONS, _docx.simulate, _docx.sniff,
        "10 documents / 27 pages compared with real AnalyzeDocument output of Word's PDF export"))
    register_format(FormatSimulator(
        _pdf.NAME, _pdf.EXTENSIONS, _pdf.simulate, _pdf.sniff,
        "PDFs with a text layer, compared with real AnalyzeDocument output of the same PDF (needs pdfplumber)"))
    register_format(FormatSimulator(
        _html.NAME, _html.EXTENSIONS, _html.simulate, _html.sniff,
        "HTML documents, compared with real AnalyzeDocument output of the PDF Chrome prints from them"))


_register_builtin()
