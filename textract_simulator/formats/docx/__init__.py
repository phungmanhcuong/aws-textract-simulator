"""Textract simulation for .docx (WordprocessingML): read with python-docx, lay out like Microsoft Word, emit blocks.

Validated against real Amazon Textract output (AnalyzeDocument LAYOUT + TABLES on Word's PDF export of the same file):
see docs/real-textract-findings.md and tests/test_real_textract.py.
"""
from __future__ import annotations

import hashlib
import io
import zipfile
from typing import Callable, Optional

import docx
from lxml import etree

from ...core.emit import _emit
from .layout import _Layout, _header_footer_table
from .reader import LRPB, P, PPR, _Para, _Reader, _Table, _sect, q

NAME = "docx"
EXTENSIONS = (".docx",)


def sniff(data: bytes) -> bool:
    """True for a WordprocessingML package: a zip holding word/document.xml."""
    if data[:2] != b"PK":
        return False
    try:
        return "word/document.xml" in zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile:
        return False


def simulate(data: bytes, feats: set, response: str, confidence: float,
             ocr_images: Optional[Callable[[bytes], dict]] = None) -> dict:
    """Textract-shaped response for the .docx bytes (feats: subset of {"LAYOUT", "TABLES"})."""
    doc = docx.Document(io.BytesIO(data))
    body = doc.element.body
    rd = _Reader(doc, ocr_images)
    items = rd.read_story(body)
    sect_els = [p.find(PPR).find(q("w:sectPr")) for p in body.iter(P)
                if p.find(PPR) is not None and p.find(PPR).find(q("w:sectPr")) is not None]
    sections = [_sect(e) for e in sect_els] + [_sect(body.find(q("w:sectPr")))]
    if items and isinstance(items[-1], _Table):
        # Word always ends a document with a paragraph mark: a body that ends with a table gets an empty final
        # paragraph, which can spill onto a page of its own (real output: a 4th page holding only the header)
        items.append(rd.read_para(etree.Element(P)))
    rendered = body.find(".//" + LRPB) is not None
    rd.has_title = any(isinstance(it, _Para) and "title" in it.names and it.text().strip() for it in items)
    hf = _header_footer_table(doc, sections)
    lay = _Layout(rd, sections, rendered, hf)
    lay.run(items)
    lay.endnotes()
    lay.decorate(hf)
    seed = hashlib.sha256(data + ",".join(sorted(feats)).encode() + response.encode()).digest()
    return _emit(lay.pages, feats, response, float(confidence), seed)
