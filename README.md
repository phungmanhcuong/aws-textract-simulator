# aws-textract-simulator

This package returns the JSON that Amazon Textract's **AnalyzeDocument / GetDocumentAnalysis (FeatureTypes
`LAYOUT` + `TABLES`)** would return for a document, without OCR, so code written for Textract responses can take
the document unchanged:

- **`.docx`**, which Textract does not accept: laid out the way Word prints it.
- **PDF**: the words are read from the PDF's text layer (exact, no OCR slips) and the structure from the page layout.
  Pages without a text layer (scans) go to an OCR function you pass, for example a Textract call.

Each format is one simulator plugged into a shared core, and each is validated against real Textract output kept in
this repository.

> Not affiliated with Amazon Web Services. "Amazon Textract" is a trademark of Amazon.com, Inc. or its affiliates.

## Install

```bash
pip install "aws-textract-simulator[pdf] @ git+https://github.com/phungmanhcuong/aws-textract-simulator"
```

Python 3.10+. `.docx` needs only `python-docx`; the `pdf` extra adds `pdfplumber` (MIT).

## Use

```python
from textract_simulator import analyze_document, detect_document_text, paginate

resp = analyze_document("contract.docx")                       # like GetDocumentAnalysis: JobStatus, Page on blocks
resp = analyze_document("contract.docx", response="sync")      # like AnalyzeDocument: no Page field
resp = analyze_document(data, filename="contract.docx")        # bytes or a file object work too
resp = analyze_document("contract.docx", ["TABLES"])           # FeatureTypes subset
resp = analyze_document("statement.pdf")                       # PDF: words from the text layer
text = detect_document_text("contract.docx")                   # PAGE / LINE / WORD only
pages = paginate(resp)                                         # GetDocumentAnalysis pages of 1,000 blocks + NextToken
```

```bash
textract-simulator contract.docx -o contract.json [--response sync] [--features LAYOUT,TABLES] [--paginate]
```

One router covers every format:

```python
import boto3
from textract_simulator import UnsupportedFormatError, analyze_document

def analyze(path):
    try:
        return analyze_document(path, ocr_images=ocr)           # .docx, PDF (scanned pages via ocr)
    except UnsupportedFormatError:                              # PNG / JPEG / TIFF: real Textract
        return analyze_with_textract(path)                      # your existing call

def ocr(image_png: bytes) -> dict:                              # a scanned PDF page or a picture
    return boto3.client("textract").analyze_document(Document={"Bytes": image_png},
                                                     FeatureTypes=["LAYOUT", "TABLES"])
```

The response feeds the usual parsers unchanged, e.g.
`textractor.parsers.response_parser.parse(resp)` (amazon-textract-textractor) or `trp.Document(resp)`.
Text inside embedded pictures, and a PDF page without a text layer, are read only through `ocr_images`. A scanned
page is rendered at 200 dpi and that page of the function's response is used as it is. Without the function, a PDF
with such pages raises `UnsupportedFormatError`.

## Supported formats

| Format | Status | Validation |
|---|---|---|
| `.docx` (Word 2007+) | supported | 10 documents / 27 pages against real Textract output of Word's PDF export ([findings](docs/real-textract-findings.md)) |
| `.pdf` | supported (`[pdf]` extra) | text layer + layout; 30 Word PDFs / 64 pages against real Textract output of the same PDFs, and a fresh round of Word and reportlab PDFs ([benchmark](benchmarks/docx_vs_pdf_textract/RESULTS.md)) |
| `.png` `.jpg` `.tiff` | refused | images: call Textract |
| others | not yet | see [adding a format](docs/adding-a-format.md); a format is listed only after the same real-output validation |

## How close is it to real Textract?

`python tools/real_report.py` compares the simulator with real AnalyzeDocument responses (LAYOUT + TABLES) for the
PDF that Microsoft Word exports from each fixture document. Real output is the reference.

| Measure (10 `.docx`, 27 pages) | Agreement |
|---|---|
| Page count | 10 / 10 documents |
| WORD texts, in order | 98.2% |
| LINE texts identical | 96.3% |
| Layout class of each real LAYOUT block | 93.9% |
| Tables: shape / type / title / footer | 77.8% / 83.3% / 83.3% / 77.8% |
| Table cells: text / entity types | 84.2% / 96.6% |
| Checkboxes (SELECTION_ELEMENT, status) | 100% (88 of 88) |
| WORD boxes: median error left / top / width / height | 0.41 / 0.26 / 0.28 / 0.13 pt |
| Boxes with IoU ≥ 0.75 against the real box: WORD / LINE / CELL / layout / checkbox | 85.6% / 86.5% / 85.2% / 91.7% / 86.4% |
| Field names and order | 18,088 of 18,088 blocks (sync and async) use a field sequence seen in real responses, Geometry included |

The response shape matches the real responses exactly (sync and async, block and field order, PAGE children,
1,000-block async pages, float32 coordinates, `RotationAngle` on WORDs only). The differences left are mostly
decisions of Textract's own model that nothing in the file predicts, e.g. a single line on a page called
LAYOUT_HEADER, or one Word table returned as two TABLEs. The per-document report and every rule with its evidence are
in [docs/real-textract-findings.md](docs/real-textract-findings.md).

**Geometry.** Boxes follow how real Textract draws them: a WORD box hugs the ink (its top and bottom depend on the
letters in the word), a LINE box is the union of its WORDs, a layout block covers its LINEs plus the bullets and
"____" runs that are not WORDs, a CELL is its grid cell, a checkbox box is the ink of its glyph. What is left is
layout: line breaks that differ, and blocks Textract groups differently.

## Simulator vs. converting to PDF and calling Textract

The usual way to get Textract output for a .docx is to convert it to PDF and send the PDF to Textract.
[`benchmarks/docx_vs_pdf_textract`](benchmarks/docx_vs_pdf_textract/RESULTS.md) scores both ways against ground
truth that neither produced:
- the printed words come from the text layer of Word's own PDF;
- the structure comes from the data the generator used to build each document.

The test documents are batches of 10 .docx files from generators that Gemini wrote for this test. Each batch is
scored once, before anyone looks at its documents. The PDF route here is the best case: Microsoft Word converts, then
real Textract runs LAYOUT + TABLES.

| Simulator / PDF route (first run of each batch) | Round 1 (10 documents) | Round 2 (10 new documents) |
|---|---|---|
| Table cell texts, F1 | 99.9% / 96.6%, **simulator better** | 99.1% / 97.3%, no clear difference |
| Tables with the right rows and columns | 100% / 78.3%, **simulator better** | 100% / 93.3%, no clear difference |
| Printed words, F1 | 99.7% / 100.0%, no clear difference | 99.9% / 99.7%, no clear difference |
| Headings found, checkbox states, merged cells | 100% / 100% | 100% / 100% |
| Tables with the right header rows | 96.7% / 85.8%, no clear difference | 92.5% / 100%, no clear difference |
| Word position, median distance to the printed word | 14.6 / 0.36 pt, **PDF route better** | 4.86 / 0.34 pt, **PDF route better** |

"Better" means the whole bootstrap 95% interval over the 10 documents favours one side.

- **Where the simulator is ahead:** table structure. Textract split or merged rows or columns in 5 of 10 documents in
  round 1 and 2 of 10 in round 2; the simulator got every table's shape right.
- **Where the PDF route is ahead:** where the text sits on the page, because it reads the real render.
- **Where they tie:** what the text says.
- **Cost:** the simulator is free, takes about 0.03 s per document, and needs no Word and no AWS account. The PDF route
  costs about 1 s of Word export per document plus about 2.9 s and $0.015 per page.
- **Fixes and open issues:** the round-1 problems were fixed before round 2. The two open ones from round 2 are in the
  results file.

## How it works (`.docx`)

1. **Read** the file with python-docx and its XML: text as it prints (tracked insertions kept, deletions, hidden
   text and field codes dropped; list numbers generated; PAGE / NUMPAGES fields filled), tables, sections, headers,
   footers, footnotes, text boxes, pictures, checkboxes.
2. **Lay out** like Word: line breaking with measured font widths, Word's spacing and pagination rules (larger of
   space after/before, widow control, keep-with-next, repeated table header rows, footnote space), page breaks Word
   saved in the file when present.
3. **Emit** Textract blocks with the conventions seen in real output: how text is read (dashes, quotes, bullets,
   separators, signature lines), row-major line order, layout classes, table grids, merged cells, entity types,
   titles and footers, and boxes drawn the way real Textract draws them.

```
textract_simulator/
  __init__.py, cli.py      public API and command line
  registry.py              format registry (one simulator per format)
  core/                    shared: page model, Textract response assembly, reading conventions, font metrics
  formats/docx/            the .docx simulator (reader + Word-like layout)
  evaluation.py            structure checks and agreement with real responses
tests/fixtures/docx/       documents, Word's PDFs, REAL Textract responses, generators
tools/                     collect real ground truth (AWS CLI), compare, export with Word, measure fonts
docs/                      real-Textract findings, adding a format
```

## Limits

- Positions and page breaks are computed, not rendered. Character widths and WORD box heights are measured against
  real output for Calibri and Cambria, the fonts of the test documents. Other fonts (Arial, Times New Roman, Aptos,
  the Word 365 default, and the rest) use scaled metrics: not measured, and they can wrap differently.
- Checkbox boxes are measured for ☐/☒ printed in Segoe UI Symbol and MS Gothic; Wingdings symbols and legacy form
  checkboxes use the Segoe UI Symbol values.
- `Confidence` is one value for all blocks (default 99.0); real Textract varies it per block (WORD/LINE ~100, CELL
  ~91, layout ~85-98).
- FORMS, QUERIES and SIGNATURES are not simulated.
- Not handled: text wrapping around floating objects, floating tables, right-to-left and vertical text, `.doc`.

## Tests

```bash
pip install -e ".[test]"
pytest
```

No AWS account or Word needed: the real Textract responses and Word's PDFs are fixtures. The tests check structure,
response shapes, parser compatibility (textractor, trp) and agreement with the real responses, which must not drop
below the numbers above. They also test the benchmark's scorer and check that every win it reports still holds. To add
ground truth or a format, see [docs/adding-a-format.md](docs/adding-a-format.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
