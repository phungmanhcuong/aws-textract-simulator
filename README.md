# aws-textract-simulator

Amazon Textract reads PDF, PNG, JPEG and TIFF only. This package returns the JSON that Textract's
**AnalyzeDocument / GetDocumentAnalysis (FeatureTypes `LAYOUT` + `TABLES`)** would return for documents in formats
Textract does not accept, as if the document had been printed to PDF, so code written for Textract responses can take
those files unchanged.

Each format is one simulator plugged into a shared core. The first one, **`.docx`**, is validated against real
Textract output: 10 Word documents, 31 pages, real responses kept in this repository.

> Not affiliated with Amazon Web Services. "Amazon Textract" is a trademark of Amazon.com, Inc. or its affiliates.

## Install

```bash
pip install git+https://github.com/phungmanhcuong/aws-textract-simulator
```

Python 3.10+, one dependency (`python-docx`).

## Use

```python
from textract_simulator import analyze_document, detect_document_text, paginate

resp = analyze_document("contract.docx")                       # like GetDocumentAnalysis: JobStatus, Page on blocks
resp = analyze_document("contract.docx", response="sync")      # like AnalyzeDocument: no Page field
resp = analyze_document(data, filename="contract.docx")        # bytes or a file object work too
resp = analyze_document("contract.docx", ["TABLES"])           # FeatureTypes subset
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
        return analyze_document(path)                           # .docx (and future formats)
    except UnsupportedFormatError:                              # PDF / PNG / JPEG / TIFF: real Textract
        return analyze_with_textract(path)                      # your existing call
```

The response feeds the usual parsers unchanged, e.g.
`textractor.parsers.response_parser.parse(resp)` (amazon-textract-textractor) or `trp.Document(resp)`.
Text inside embedded pictures is read only if you pass a reader:
`analyze_document(path, ocr_images=lambda b: boto3.client("textract").detect_document_text(Document={"Bytes": b}))`.

## Supported formats

| Format | Status | Validation |
|---|---|---|
| `.docx` (Word 2007+) | supported | 10 documents / 31 pages against real Textract output of Word's PDF export ([findings](docs/real-textract-findings.md)) |
| `.pdf` `.png` `.jpg` `.tiff` | refused | Textract reads them natively: call Textract |
| others | not yet | see [adding a format](docs/adding-a-format.md); a format is listed only after the same real-output validation |

## How close is it to real Textract?

`python tools/real_report.py` compares the simulator with real AnalyzeDocument responses (LAYOUT + TABLES) for the
PDF that Microsoft Word exports from each fixture document. Real output is the reference.

| Measure (10 `.docx`, 31 pages) | Agreement |
|---|---|
| Page count | 10 / 10 documents |
| WORD texts, in order | 98.2% |
| LINE texts identical | 96.3% |
| Layout class of each real LAYOUT block | 93.9% |
| Tables: shape / type / title / footer | 77.8% / 83.3% / 83.3% / 77.8% |
| Table cells: text / entity types | 84.2% / 96.6% |
| Checkboxes (SELECTION_ELEMENT, status) | 100% (88 of 88) |
| Mean word box error, left / top | 0.31% / 0.16% of the page |
| Field names and order | 18,088 of 18,088 blocks (sync and async) use a field sequence seen in real responses |

The response shape matches the real responses exactly (sync and async, block and field order, PAGE children,
1,000-block async pages). The differences left are mostly decisions of Textract's own model that nothing in the file
predicts, e.g. a single line on a page called LAYOUT_HEADER, or one Word table returned as two TABLEs. The per-document
report and every rule with its evidence are in [docs/real-textract-findings.md](docs/real-textract-findings.md).

## How it works (`.docx`)

1. **Read** the file with python-docx and its XML: text as it prints (tracked insertions kept, deletions, hidden
   text and field codes dropped; list numbers generated; PAGE / NUMPAGES fields filled), tables, sections, headers,
   footers, footnotes, text boxes, pictures, checkboxes.
2. **Lay out** like Word: line breaking with measured font widths, Word's spacing and pagination rules (larger of
   space after/before, widow control, keep-with-next, repeated table header rows, footnote space), page breaks Word
   saved in the file when present.
3. **Emit** Textract blocks with the conventions seen in real output: how text is read (dashes, quotes, bullets,
   separators, signature lines), row-major line order, layout classes, table grids, merged cells, entity types,
   titles and footers.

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

- Positions and page breaks are computed, not rendered. They are measured to be close for Calibri, Cambria, Arial and
  Times New Roman; other fonts (including Aptos, the Word 365 default) use scaled metrics and can wrap differently.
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
below the numbers above. To add ground truth or a format, see [docs/adding-a-format.md](docs/adding-a-format.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
