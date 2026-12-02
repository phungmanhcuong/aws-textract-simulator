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
| `.pdf` | supported (`[pdf]` extra) | 145 PDFs / 278 pages from Word, Pages, Chrome, ReportLab and PyMuPDF against real Textract output of the same PDFs, including a held-out round scored once with frozen code ([results](#pdf-simulator-vs-real-textract-on-the-same-pdf)) |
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
| Layout class of each real LAYOUT block | 94.7% |
| Tables: shape / type / title / footer | 77.8% / 83.3% / 83.3% / 77.8% |
| Table cells: text / entity types | 84.2% / 96.6% |
| Checkboxes (SELECTION_ELEMENT, status) | 100% (88 of 88) |
| WORD boxes: median error left / top / width / height | 0.41 / 0.26 / 0.28 / 0.13 pt |
| Boxes with IoU ≥ 0.75 against the real box: WORD / LINE / CELL / layout / checkbox | 85.6% / 86.5% / 85.2% / 91.8% / 86.4% |
| Field names and order | 18,088 of 18,088 blocks (sync and async) use a field sequence seen in real responses, Geometry included |

(The layout figure was 93.9% until the comparison started to count a tie between two real blocks with the same
text, such as a one-item list and its item, for the block of the same class; the simulator did not change.)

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

The test documents are batches of .docx files (10 in rounds 1 and 2, 5 in round 3) from generators that Gemini wrote
for this test. Each batch is scored once, before anyone looks at its documents. The PDF route here is the best case:
Microsoft Word converts, then real Textract runs LAYOUT + TABLES.

| Simulator / PDF route (first run of each batch) | Round 1 (10 documents) | Round 2 (10 new documents) | Round 3 (5 new documents) |
|---|---|---|---|
| Table cell texts, F1 | 99.9% / 96.6%, **simulator better** | 99.1% / 97.3%, no clear difference | 99.8% / 97.1%, no clear difference |
| Tables with the right rows and columns | 100% / 78.3%, **simulator better** | 100% / 93.3%, no clear difference | 100% / 83.3%, no clear difference |
| Printed words, F1 | 99.7% / 100.0%, no clear difference | 99.9% / 99.7%, no clear difference | 99.7% / 100.0%, no clear difference |
| Headings found, checkbox states, merged cells | 100% / 100% | 100% / 100% | 100% / 100% |
| Heading blocks that are headings | 100% / 100% | 99.0% / 97.5%, no clear difference | 88.3% / 100%, no clear difference |
| Tables with the right header rows | 96.7% / 85.8%, no clear difference | 92.5% / 100%, no clear difference | 86.7% / 83.3%, no clear difference |
| Word position, median distance to the printed word | 14.6 / 0.36 pt, **PDF route better** | 4.86 / 0.34 pt, **PDF route better** | 7.23 / 0.36 pt, **PDF route better** |

"Better" means the whole bootstrap 95% interval over the batch's documents favours one side.

- **Where the simulator is ahead:** table structure. Textract split or merged rows or columns in 5 of 10 documents in
  round 1, 2 of 10 in round 2 and 2 of 5 in round 3; the simulator got every table's shape right.
- **Where the PDF route is ahead:** where the text sits on the page, because it reads the real render.
- **Where they tie:** what the text says.
- **Cost:** the simulator is free, takes about 0.03 s per document, and needs no Word and no AWS account. The PDF route
  costs about 1 s of Word export per document plus about 2.9 s and $0.015 per page.
- **Fixes and open issues:** the round-1 problems were fixed before round 2. Signature tables (a column header row
  and party-name headings that real Textract does not give) were fixed afterwards: header rows right on 4 more
  documents and heading precision up on 3, none worse. Open: page breaks that differ from Word's in 2 documents, and
  a list level Word does not print (round 2).
- **Later rounds:** rounds 8, 9 and the held-out round 12 also scored the .docx simulator, against PDFs exported by
  Word and by Apple Pages. On the held-out round (10 PDFs) every structure measure is equal (100%) and real Textract is
  clearly better on word positions (4.62 vs 0.32 pt): 1.38 vs 0.31 pt on Word's PDFs, 7.86 vs 0.32 pt on Pages'
  PDFs, whose layout the simulator does not model (it lays the .docx out the way Word does).

## PDF: simulator vs. real Textract on the same PDF

For a PDF, the simulator reads the text layer instead of running OCR, so the words are the ones in the file. The
structure (tables, headings, lists, checkboxes, page headers and footers) is inferred from the page layout. The rules
were developed over 12 benchmark rounds of documents from five PDF producers: Microsoft Word, Apple Pages, Chrome
(HTML printed to PDF), ReportLab and PyMuPDF.

### Held-out round: documents the simulator had not seen

Round 12 is the answer to "is it better than real Textract". The code was frozen and pushed (c9e2860) before its 25
documents were generated, they were scored once, and nothing was changed after. PDF simulator / real Textract on the
same PDFs, against the documents' ground truth:

| Measure | 25 PDFs | Word (5) | Pages (5) | Chrome (5) | ReportLab (5) | PyMuPDF (5) |
|---|---|---|---|---|---|---|
| Table cell texts, F1 | 95.0 / 97.7% | 100 / 100% | 100 / 100% | 91.8 / 92.0% | 100 / 97.5% | 83.1 / 98.8% |
| Tables with the right rows and columns | 92 / 94% | 100 / 100% | 100 / 100% | 80 / 80% | 100 / 90% | 80 / 100% |
| Merged cells found | 100 / 94.4% | 100 / 100% | 100 / 100% | 100 / 75% | 100 / 100% | 100 / 100% |
| Header rows, checkbox states, tables found | 100 / 100% | 100 / 100% | 100 / 100% | 100 / 100% | 100 / 100% | 100 / 100% |
| Headings found / heading blocks that are headings | 99.1 / 99.6%, 96.8 / 97.5% | 100 / 100% | 100 / 100% | 95.6 / 97.8%, 100 / 100% | 100 / 100%, 84.0 / 87.5% | 100 / 100% |
| List items found | 97.8 / 100% | 95.8 / 100% | 95.8 / 100% | 100 / 100% | 100 / 100% | 100 / 100% |

- **Verdict:** no structure measure is clearly different (bootstrap 95% intervals over documents), overall or for any
  producer. The simulator is clearly better on printed words (100 vs 99.8%), but that is close to circular: the
  ground truth is the PDF's own text layer, which the simulator reads.
- **Where it lost:** a PyMuPDF table with only horizontal rules running over two pages (cells 15%), and a two-column
  newsletter (cells 61%); multi-column pages under a full-width title are an open item (rounds 9, 10, 12).
- **Agreement with real Textract on these 25 PDFs** (how alike the two outputs are, not which is right): words 98.3%,
  lines 97.3%, layout 87.7%, cell texts 84.1%, table titles 52.8%, table footers 75.0%, all lower than on the PDFs the
  rules were developed on.

### Rounds 4-11: improving on new documents

Each round brought 10 new documents from two producers, scored once before anyone looked at them; the causes of what
lost were then fixed and every earlier round re-checked (no per-document measure got worse). On first runs, real
Textract was clearly better on 7 measures in round 4 (Chrome and PyMuPDF, then new to the rules) and on none in rounds
5 to 11. Pooled, the 80 first-run documents of rounds 4-11 still favour real Textract on cells (91.7 vs 95.7%),
merged cells, header rows, checkboxes (80.4 vs 100%), heading precision and lists (84.3 vs 99.6%), mostly from the
early rounds; the held-out round above is what the final code does. Per round in
[RESULTS.md](benchmarks/docx_vs_pdf_textract/RESULTS.md).

### Agreement with real Textract on the same PDFs

145 PDFs, 278 pages (45 exported by Word, 15 by Pages, 30 made by ReportLab, 30 printed by Chrome, 25 drawn by
PyMuPDF; `tests/test_pdf.py`):

| Measure | Agreement |
|---|---|
| WORD texts in order / LINE texts identical | 98.7% / 97.2% |
| Layout class of each real LAYOUT block | 89.4% |
| Tables: shape / type / title / footer | 87.0% / 93.3% / 72.2% / 88.0% |
| Table cells: text / entity types | 93.8% / 94.2% |
| Checkboxes (status) | 100% |
| Boxes with IoU ≥ 0.75 against the real box: WORD / LINE / CELL / layout / checkbox | 98.6% / 99.6% / 98.0% / 95.4% / 99.2% |

Where real Textract reads a page differently from the document (a KPI card grid as one key/value block, a menu without
its tables), the simulator follows the document, which lowers agreement but not correctness.

- **Cost:** about 0.1-0.3 s per page, with no AWS call except for pages without a text layer. Real Textract took about
  2.5 s and $0.015 per page.

## How it works

1. **Read** the file with python-docx and its XML: text as it prints (tracked insertions kept, deletions, hidden
   text and field codes dropped; list numbers generated; PAGE / NUMPAGES fields filled), tables, sections, headers,
   footers, footnotes, text boxes, pictures, checkboxes.
2. **Lay out** like Word: line breaking with measured font widths, Word's spacing and pagination rules (larger of
   space after/before, widow control, keep-with-next, repeated table header rows, footnote space), page breaks Word
   saved in the file when present.
3. **Emit** Textract blocks with the conventions seen in real output: how text is read (dashes, quotes, bullets,
   separators, signature lines), row-major line order, layout classes, table grids, merged cells, entity types,
   titles and footers, and boxes drawn the way real Textract draws them.

For a PDF, steps 1 and 2 are replaced:

1. **Read** the PDF with pdfplumber: characters with font, size and baseline (glyphs pdfminer cannot decode in
   embedded fonts, such as Apple Pages' ligatures, are read again with PDFium); ruling lines, rectangles, fills and
   general paths; images; checkbox glyphs, drawn and rounded squares, and AcroForm checkboxes.
2. **Infer the structure:**
   - tables from ruling lines (border pieces joined), from cell backgrounds that tile a grid, from zebra row bands,
     and from column-aligned rows (header rows aligned differently, section rows, wrapped and vertically centred
     cells, dot leaders);
   - text columns from gutters, so LINEs never run across them;
   - running headers, footers and page numbers from repetition and position;
   - paragraphs, headings, lists, key/value groups and figures.

   A page without a text layer is rendered at 200 dpi and sent to `ocr_images`, and that page of its response is
   spliced in.

```
textract_simulator/
  __init__.py, cli.py      public API and command line
  registry.py              format registry (one simulator per format)
  core/                    shared: page model, Textract response assembly, reading conventions, font metrics
  formats/docx/            the .docx simulator (reader + Word-like layout)
  formats/pdf/             the PDF simulator (text-layer reader + layout inference)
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
- PDF: tested on PDFs from Word for Mac and Apple Pages (Quartz), Chrome (Skia), ReportLab and PyMuPDF.
  - Multi-column pages under a full-width title are read as tables or with lines across the columns (open).
  - A table with only horizontal rules that runs over two pages can lose its columns (held-out round, one document).
  - Characters that a PDF gives no Unicode mapping for come out as `(cid:N)` (ReportLab's bullet is mapped).
  - An OCR'd PDF is read as its invisible text layer.
  - Rotated and vertical text are not handled.
  - Borderless tables, headings and page headers are inferred from the layout and can differ from Textract's model.

## Tests

```bash
pip install -e ".[test,pdf]"
pytest
```

No AWS account or Word needed: the real Textract responses and the PDFs are fixtures (the PDF tests are skipped
without pdfplumber). The tests check structure,
response shapes, parser compatibility (textractor, trp) and agreement with the real responses, which must not drop
below the numbers above. They also test the benchmark's scorer and check that every win it reports still holds. To add
ground truth or a format, see [docs/adding-a-format.md](docs/adding-a-format.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
