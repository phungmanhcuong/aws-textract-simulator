# Adding a document format

Amazon Textract reads PDF, PNG, JPEG and TIFF. Each other format becomes one subpackage of
`textract_simulator/formats/` that answers: what would Textract return for this document printed to PDF?

## 1. The simulator function

```python
def simulate(data: bytes, feats: set, response: str, confidence: float, ocr_images=None) -> dict:
    """feats: subset of {"LAYOUT", "TABLES", "FORMS", "SIGNATURES"} (questions are answered from the finished response); response: "async" or "sync"; confidence: a number (the package
    turns "realistic" into a placeholder number and replaces it afterwards, so a format never sees the string)."""
```

Most formats should not build blocks themselves. Lay the document out into the page model of
`textract_simulator.core.model` and let `textract_simulator.core.emit.build_response` write the response: it already
follows real Textract output (block and field order, PAGE children, `Page` field rules, table grids, entity types,
title/footer blocks, layout lists, row-major line order). The `.docx` simulator is the reference implementation:

| Piece | `.docx` |
|---|---|
| read the file into paragraphs / tables / sections with the text as it prints | `formats/docx/reader.py` |
| lay it out into pages (line breaking, pagination, tables, headers, notes) | `formats/docx/layout.py` |
| page model | `core/model.py` (`Page`, `Line`, `Word`, `Selection`, `Cell`, `TableFragment`, `LayoutRegion`) |
| text as Textract reads it (dashes, quotes, separators, underscores) | `core/ocr.py` (`reading_kind`) |
| font metrics | `core/fonts.py` |

## 2. Register it

```python
from textract_simulator import FormatSimulator, register_format
register_format(FormatSimulator("odt", (".odt",), simulate, sniff=lambda data: ..., validation="..."))
```

Built-in formats are registered in `textract_simulator/registry.py`.

## 3. Validate it against real Textract before calling it supported

1. Make 5-10 realistic test documents with the features people use in that format (tables, lists, headers, columns,
   checkboxes, pictures). Keep the generator under `tests/fixtures/<format>/generators/`.
2. Render them to PDF with the application people use for that format (for `.docx`: Microsoft Word,
   `tools/word_export.py`).
3. Collect real responses: `python tools/run_textract.py tests/fixtures/<format>/pdf/*.pdf --out tests/fixtures/<format>/real/sync`
   (one billed AnalyzeDocument call per page) and, once, `bash tools/async_job.sh some.pdf tests/fixtures/<format>/real/async`.
4. Measure: `python tools/real_report.py` (all formats) and `python tools/compare_real.py DOC real/DOC.p1.json ...`
   (page by page). Fix the simulator until the numbers stop improving; accept only what the real output shows.
5. Add a test with the measured thresholds, like `tests/test_real_textract.py`.
