# How it works

Each format is one simulator plugged into a shared core. A simulator turns the file into a page model (words with
positions, tables, layout regions); the core writes that model as a Textract response.

```mermaid
flowchart LR
    D[".docx"] --> DR["read<br/>python-docx + XML"] --> DL["lay out like Word<br/>line breaks, pagination"]
    H["HTML"] --> HB["build a Word document<br/>python-docx"] --> DR
    P["PDF"] --> PR["read text layer<br/>pdfplumber"] --> PL["infer structure<br/>tables, columns, headings"]
    I["scan, photo"] --> O
    P -. "page without text layer" .-> O(["OCR extra: clean, straighten, read<br/>or your ocr_images function"])
    DL --> M[("page model<br/>core/model.py")]
    PL --> M
    O -- "words, rulings, boxes" --> PL
    O -. "blocks of your function" .-> E
    M --> E["emit<br/>core/emit.py"] --> J["Textract-shaped JSON"]
```

## `.docx`

1. **Read** the file with python-docx and its XML: text as it prints (tracked insertions kept; deletions, hidden text
   and field codes dropped; list numbers generated; PAGE / NUMPAGES fields filled), tables, sections, headers,
   footers, footnotes, text boxes, pictures, checkboxes.
2. **Lay out** like Word: line breaking with measured font widths, Word's spacing and pagination rules (the larger of
   space after and space before, widow control, keep-with-next, repeated table header rows, footnote space), and the
   page breaks Word saved in the file when present.
3. **Emit** Textract blocks with the conventions seen in real output.

## HTML

1. **Read** the HTML with the standard library's parser, and its `<style>` rules, inline styles and `@page` rule.
2. **Build a Word document** in memory (python-docx): headings, paragraphs with their fonts and spacing, lists,
   tables with spans, header rows, borders, shading and content-sized columns, checkboxes, blanks, page breaks, flex
   rows and grids as columns, page-number boxes as footers.
3. **Lay out and emit** with the `.docx` simulator.

## PDF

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
3. **Scanned pages:** a page without a text layer is read as a picture (next section). With an `ocr_images` function it is
   rendered at 200 dpi and sent there instead, and that page of its response is spliced in unchanged.

## Scans and photos

1. **Clean** the picture: even light, show-through and specks removed, tilt, quarter turns and camera angles straightened.
2. **Read** it with RapidOCR, and find rulings, shading, bullets and checkboxes.
3. **Infer the structure** with the PDF rules, and give every box on the picture as it came.

## Emit: the conventions of real output

| What | Convention | Where |
|---|---|---|
| Text | dashes become "-", curly quotes straight; bullets, lone separators and "____" runs are not WORDs | `core/ocr.py` |
| Order | per page: PAGE, LINEs, WORDs, SELECTION_ELEMENTs, TABLEs with cells, titles and footers, LAYOUT blocks; LINEs row-major across columns | `core/emit.py` |
| Tables | a CELL for every grid position, MERGED_CELL over merged regions, entity types, one TABLE per page for a table that continues | `core/emit.py` |
| Boxes | a WORD box hugs the ink, a LINE is the union of its WORDs, a CELL is its grid cell, a checkbox is its glyph's ink | `core/fonts.py`, `core/model.py` |
| Numbers | float32 coordinates, `RotationAngle` on WORDs only | `core/emit.py` |
| Forms | KEY_VALUE_SET pairs from label/value patterns (`FORMS`) | `core/forms.py` |
| Confidence | one number, or `"realistic"`: per block type from the distribution real Textract shows | `core/confidence.py` |

## The boto3 hook

`textract_simulator/hook.py` holds `Simulator`: it registers a `before-call` handler on every Textract client, reads
the document (bytes, or an S3 object through a boto3 S3 client), runs `analyze_document`, and answers as the operation
would, with the errors and job states recorded on real Textract (424 calls in `tests/fixtures/api/recorded`, made with
`tools/recorder`). The operations themselves are in `textract_simulator/api/`, one file per family.
`textract_simulator/reader.py` holds `view()`.

Every convention, with the count of real cases that show it, is in
[real Textract findings](real-textract-findings.md).

## Layout of the code

```text
textract_simulator/
  __init__.py, cli.py      public API and command line
  registry.py              format registry (one simulator per format)
  hook.py, pytest_plugin.py  Simulator for boto3, and the pytest fixtures
  reader.py                view()
  api/                     the 38 operations: documents, jobs, papers, adapters, Insights, errors, limits
  core/                    shared: page model, response assembly, forms, queries, signatures, invoices, IDs, loan papers
  formats/docx/            the .docx simulator (reader + Word-like layout)
  formats/pdf/             the PDF simulator (text-layer reader + layout inference)
  formats/html/            the HTML simulator (HTML and CSS reader, builds a .docx for the .docx simulator)
  formats/image/           scans and photos (cleaning, OCR, rulings, then the PDF rules)
  evaluation.py            structure checks and agreement with real responses
tests/fixtures/            documents, PDFs, REAL Textract responses, generators
benchmarks/                rounds of generated documents with ground truth
tests/aws_facts.py, tests/mocks/  what S3, SNS and STS answer in the tests (mockkit stubs)
tools/                     collect real responses (AWS CLI), compare, export with Word, generate docs
```
