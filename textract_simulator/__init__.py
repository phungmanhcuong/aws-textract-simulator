"""aws-textract-simulator: Amazon Textract-shaped output for PDF, scans and photos, .docx and HTML.

For PDF (read from its text layer), pictures and scanned pages (read with the [ocr] extra or an OCR function you pass),
.docx (laid out as Word prints it) and HTML, this package returns what Textract would return for the printed document, so
code written for Textract responses can take those files unchanged. `Simulator` answers boto3's Textract clients.

    from textract_simulator import analyze_document
    response = analyze_document("contract.docx")                       # like GetDocumentAnalysis, LAYOUT + TABLES
    response = analyze_document("contract.pdf", response="sync")       # like AnalyzeDocument (needs the [pdf] extra)
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from .core.emit import paginate
from .registry import (
    FormatSimulator,
    UnsupportedFormatError,
    detect_format,
    get_format,
    register_format,
    supported_formats,
)

__version__ = "0.4.0"
__all__ = ["analyze_document", "detect_document_text", "analyze_docx", "paginate", "register_format",
           "supported_formats", "FormatSimulator", "UnsupportedFormatError", "FEATURE_TYPES", "Simulator", "view"]


def __getattr__(name):
    """Simulator (the boto3 hook, needs boto3) and view are loaded on first use."""
    if name == "Simulator":
        from .hook import Simulator
        return Simulator
    if name == "view":
        from .reader import view
        return view
    raise AttributeError(name)

FEATURE_TYPES = ("LAYOUT", "TABLES", "FORMS", "QUERIES", "SIGNATURES")
DEFAULT_FEATURE_TYPES = ("LAYOUT", "TABLES")


def _read(document, filename: Optional[str]):
    if isinstance(document, (bytes, bytearray)):
        return bytes(document), filename
    if isinstance(document, (str, Path)):
        return Path(document).read_bytes(), filename or str(document)
    data = document.read()
    return data, filename or getattr(document, "name", None)


def analyze_document(document, feature_types=DEFAULT_FEATURE_TYPES, response: str = "async", confidence=99.0,
                     ocr_images: Optional[Callable[[bytes], dict]] = None, filename: Optional[str] = None,
                     format: Optional[str] = None, queries=None, answers: Optional[dict] = None) -> dict:
    """Textract-shaped response for a PDF, a picture (with the [ocr] extra), a .docx or an HTML document.

    document       path, bytes or binary file object
    feature_types  any of "LAYOUT", "TABLES", "FORMS", "QUERIES", "SIGNATURES" (as boto3 FeatureTypes); empty gives the DetectDocumentText shape
    response       "async": like GetDocumentAnalysis (JobStatus, Page on every block), all pages in one dict
                   (paginate() splits it into 1,000-block pages); "sync": like AnalyzeDocument (no Page field)
    confidence     the value of every Confidence field (0-100), or "realistic": a value per block drawn from the
                   distribution real Textract shows for that block type (the same document always gets the same
                   values)
    ocr_images     optional callable(image_bytes) -> Textract response, e.g.
                   lambda b: boto3.client("textract").detect_document_text(Document={"Bytes": b}); reads text
                   inside embedded pictures, and for a PDF the pages without a text layer (scans): such a page is
                   rendered at 200 dpi and that page of the returned response is used as it is (without the
                   function a PDF with such pages raises UnsupportedFormatError)
    filename       name used to pick the format when `document` is bytes or a file object
    queries        the questions of QUERIES: texts, or {"Text", "Alias", "Pages"} as in boto3
    answers        {question: answer} to give instead of looking for one on the page (None: no answer)
    format         force a format by name ("docx", "pdf") instead of detecting it
    """
    feats = {f.upper() for f in (feature_types or ())}
    unknown = feats - set(FEATURE_TYPES)
    if unknown:
        raise ValueError(f"unsupported feature types: {sorted(unknown)} (supported: {', '.join(FEATURE_TYPES)})")
    if ("QUERIES" in feats) != bool(queries):
        raise ValueError("queries must be given together with the feature type QUERIES")
    if response not in ("async", "sync"):
        raise ValueError('response must be "async" or "sync"')
    data, name = _read(document, filename)
    sim = get_format(format) if format else detect_format(data, name)
    value = 99.03125 if confidence == "realistic" else float(confidence)    # a placeholder no real response is likely to hold
    out = sim.simulate(data, feats - {"QUERIES"}, response, value, ocr_images)
    if confidence == "realistic":
        from .core.confidence import realistic
        out = realistic(out, value)
    if queries:
        from .core.queries import add_answers, as_queries, norm
        known = sim.simulate(data, {"TABLES", "FORMS", "LAYOUT"}, response, value, ocr_images)
        add_answers(out, known, as_queries(queries), 99.0 if confidence == "realistic" else value,
                    {norm(q): a for q, a in (answers or {}).items()})
        if "DetectDocumentTextModelVersion" in out:         # QUERIES alone is still AnalyzeDocument
            out["AnalyzeDocumentModelVersion"] = out.pop("DetectDocumentTextModelVersion")
    return out


def detect_document_text(document, response: str = "async", **kwargs) -> dict:
    """Like DetectDocumentText / GetDocumentTextDetection: PAGE, LINE and WORD blocks only."""
    return analyze_document(document, (), response, **kwargs)


def analyze_docx(document, feature_types=DEFAULT_FEATURE_TYPES, response: str = "async", confidence=99.0,
                 ocr_images: Optional[Callable[[bytes], dict]] = None) -> dict:
    """analyze_document() for a .docx."""
    return analyze_document(document, feature_types, response, confidence, ocr_images, format="docx")
