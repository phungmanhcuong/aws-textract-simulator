<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img alt="aws-textract-simulator" src="docs/assets/logo-light.svg" width="420">
  </picture>
</p>

<p align="center"><em>Amazon Textract on your own computer: the same API and JSON for PDF, scans, .docx and HTML, checked against real Textract.</em></p>

<p align="center">
  <a href="https://github.com/phungmanhcuong/aws-textract-simulator/actions/workflows/tests.yml"><img src="https://github.com/phungmanhcuong/aws-textract-simulator/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/python-3.10%20%7C%203.13%20%7C%203.14-3776AB?logo=python&logoColor=white" alt="Python 3.10 | 3.13 | 3.14">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json" alt="Ruff"></a>
</p>

---

aws-textract-simulator returns the JSON that Amazon Textract would return for a document, so code written for Textract
takes it unchanged. It answers **all 38 operations of boto3** (documents, invoices, identity and loan papers, jobs,
adapters, Insights) and every `FeatureType` (`LAYOUT`, `TABLES`, `FORMS`, `QUERIES`, `SIGNATURES`). It reads the file on
your computer: no AWS account, no network, no cost per page.

## Highlights

| | |
|---|---|
| 📄 **`.docx` and HTML, which Textract does not accept** | `.docx` laid out the way Microsoft Word prints it: line breaks, pages, tables, headers, footnotes; HTML read for its text and structure |
| 🔎 **PDF without OCR slips** | Words come from the PDF's text layer; tables, columns, headings and lists from the page layout |
| 🧱 **The real response shape** | Sync and async shapes, block order, field order, 1,000-block pages, float32 geometry |
| ✅ **Measured against real Textract** | Real responses for 218 PDFs / 403 pages and 424 recorded API calls are in the repository; tests fail if agreement drops |
| 🔌 **Your parser works unchanged** | `textractor` and `trp` read the output as they read a real response |
| 🖼️ **Scans and photos** | PNG, JPEG, TIFF and scanned PDF pages are cleaned, straightened and read with a free OCR engine (`[ocr]` extra) |
| ❓ **Questions and signatures** | `QUERIES` with aliases and pages, `SIGNATURES` drawn or scanned; a test can set any answer |
| 🧾 **Invoices, IDs, loan papers** | `AnalyzeExpense`, `AnalyzeID`, `AnalyzeLending` with their jobs, by rules: weaker than real Textract on layouts they have not met ([how much](docs/limits.md#not-simulated)) |
| 🧠 **Adapters and Insights** | projects, blueprints, jobs and their S3 files: 145 recorded calls answered as real Textract does |
| ⚡ **Fast and free** | About 0.01 s per `.docx`, 0.04 s per PDF page and 2 to 4 s per scan, against 2.5 s and $0.015 per page |

## Installation

```bash
pip install "aws-textract-simulator[pdf,ocr,boto3] @ git+https://github.com/phungmanhcuong/aws-textract-simulator@v0.4.0"
```

Python 3.10+. `.docx` needs only `python-docx`; the `pdf` extra adds `pdfplumber`, the `ocr` extra a free OCR engine
(RapidOCR, about 30 MB of models, nothing is sent anywhere).

## A 30-second example

<!-- file: examples/quickstart.py -->
```python
from pathlib import Path

from textract_simulator import analyze_document

response = analyze_document(Path(__file__).parent / "invoice.docx")  # LAYOUT + TABLES, like GetDocumentAnalysis

blocks = response["Blocks"]
lines = [b["Text"] for b in blocks if b["BlockType"] == "LINE"]
tables = [b for b in blocks if b["BlockType"] == "TABLE"]
cells = [b for b in blocks if b["BlockType"] == "CELL"]

print(response["JobStatus"], "-", response["DocumentMetadata"]["Pages"], "page")
print(len(lines), "lines; first:", lines[0])
print(len(tables), "tables,", len(cells), "cells")
```

<!-- output: examples/quickstart.py -->
```text
SUCCEEDED - 1 page
67 lines; first: MERIDIAN CLOUD SYSTEMS, INC.
2 tables, 56 cells
```

The same call reads a PDF, and one option switches the shape:

```python
resp = analyze_document("statement.pdf")                       # PDF: words from the text layer
resp = analyze_document("contract.docx", response="sync")      # like AnalyzeDocument: no Page field
resp = analyze_document("contract.docx", ["TABLES"])           # FeatureTypes subset
resp = analyze_document("claim_form.pdf", ["FORMS", "TABLES"]) # key/value pairs and checkboxes
text = detect_document_text("contract.docx")                   # PAGE / LINE / WORD only
pages = paginate(resp)                                         # 1,000-block pages + NextToken
```

```bash
textract-simulator contract.docx -o contract.json [--response sync] [--features LAYOUT,TABLES] [--paginate]
```

> [!TIP]
> One function can route every format: some to the simulator, others to real Textract. See
> [getting started](docs/getting-started.md#6-route-every-format-through-one-function).

## How it works

```mermaid
flowchart LR
    H["HTML"] --> HD["build a Word document"] --> DL
    D[".docx"] --> DL["lay out like Word"]
    P["PDF"] --> PL["read text layer<br/>infer structure"]
    I["scan, photo"] --> C["clean, straighten,<br/>read with OCR"] --> PL
    P -. "scanned page" .-> C
    DL --> M[("page model")]
    PL --> M
    M --> E["emit with the conventions<br/>of real Textract output"]
    E --> J["Textract-shaped JSON"]
```

Each format is one simulator plugged into a shared core. Every convention the core follows (how text is read, block
order, how each box is drawn) was taken from real responses. Details: [how it works](docs/how-it-works.md) and
[real Textract findings](docs/real-textract-findings.md).

## How close is it to real Textract?

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/agreement-dark.svg">
    <img alt="Bar chart: agreement with real Textract per measure, for .docx and PDF" src="docs/assets/agreement-light.svg">
  </picture>
</p>

<p align="center"><em>Agreement with real AnalyzeDocument output kept in this repository. Every measure, the boxes
and what the numbers do not say: <a href="docs/accuracy.md">accuracy</a>.</em></p>

Against ground truth that neither side produced ([benchmark](docs/benchmark.md), 17 rounds, four of them held out).
The first row is today's code on documents that were used to improve it; the held-out rows were scored once, on
documents nobody had seen, and say what to expect on yours:

| | Result |
|---|---|
| Version 0.4.0, all 208 PDFs of the 17 rounds | Simulator vs real Textract: words 99.98 vs 99.8%, right table shape 98.1 vs 91.8%, cells 96.7 vs 94.5%, form fields 98.3 vs 97.5%, headings 99.5 vs 98.1%, list items 99.0 vs 97.4% |
| `.docx` simulator vs "convert to PDF, call Textract" | Table structure: the simulator got every table's shape right, Textract split or merged rows in 9 of 25 documents. Word positions: Textract is better (about 0.35 pt against 5 to 15 pt) |
| PDF simulator vs real Textract, 25 held-out PDFs (round 12) | No structure measure clearly different (cells 95.0 vs 97.7%, table shapes 92 vs 94%, merged cells 100 vs 94.4%) |
| Second held-out round (round 15: 21 new documents, form fields included) | `.docx` and HTML: tables clearly better than real Textract on the PDF (cell texts 99.3 vs 91.4% and 100 vs 92.3%), form fields equal (98.0 vs 98.0%, 95.1 vs 97.2%). PDF: tables not clearly different (97.4 vs 89.5% right shape); real Textract clearly better on list items (68.4 vs 100%), form fields (88.7 vs 98.2%) and headings (96.0 vs 100%), mostly on pages set in columns |
| Last held-out round (round 17: 14 new PDFs by independent authors) | Words equal (99.7%), headings 93.6 vs 92.6%, list items 92.3 vs 92.3%, cells 87.3 vs 90.6%; real Textract clearly better on the table shape (83.5 vs 100%) and form fields (85.9 vs 99.8%). Improved since: the same 14 now give 96.4% and 99.4%, but no new documents were scored |

> [!NOTE]
> `QUERIES` are answered by searching the page, not by a language model. `Confidence` is one value for all blocks unless you ask for
> `confidence="realistic"`. Fonts other than Calibri, Cambria, Arial, Times New Roman and Aptos use unmeasured
> metrics. HTML positions are approximate. The full list is in [limits](docs/limits.md).

## Supported formats

| Format | Status | Validation |
|---|---|---|
| `.docx` (Word 2007+) | supported | 10 documents / 27 pages against real Textract output of Word's PDF export |
| `.pdf` | supported (`[pdf]` extra) | 218 PDFs / 403 pages from Word, Pages, Chrome, ReportLab and PyMuPDF against real Textract output of the same PDFs |
| `.html` | supported: text and structure; positions are approximate | 52 HTML documents against ground truth and real Textract output of Chrome's PDF ([limits](docs/limits.md#html)) |
| `.png` `.jpg` `.tiff`, scanned PDF | supported (`[ocr]` extra) | 136 scans of 17 qualities to write it, 68 unseen ones to test it, against known content and real Textract ([scans](benchmarks/scans/README.md)) |
| others | not yet | a format is listed only after the same validation: [adding a format](docs/adding-a-format.md) |

## Documentation

| Guide | What is in it |
|---|---|
| [Getting started](docs/getting-started.md) | Install, first call, response shapes, `view()`, parsers, one router for every format |
| [Testing](docs/testing.md) | The boto3 `Simulator`: sync and async calls, S3, polling, paging, failures, pytest fixtures, strict mode |
| [Migrating](docs/migrating.md) | From `Stubber`, recorded JSON or moto |
| [FAQ](docs/faq.md) | .docx through boto3, images and OCR, QUERIES, aioboto3, accuracy |
| [Reference](docs/reference.md) | Every argument, the command line, block types and top-level keys |
| [How it works](docs/how-it-works.md) | Read, lay out, emit; the layout of the code |
| [Accuracy](docs/accuracy.md) | Agreement with real Textract: text, structure, boxes |
| [Benchmark](docs/benchmark.md) | Simulator vs real Textract against ground truth, method and results |
| [Comparison](docs/comparison.md) | 14 other open-source parsers on the same documents, and what was learned from them |
| [Real Textract findings](docs/real-textract-findings.md) | What real Textract returns, with the count of cases behind each rule |
| [Limits](docs/limits.md) | What is not simulated or only approximate |
| [Stories](docs/stories.md) | Tests as Given / When / Then: what the simulator is checked to do |
| [Adding a format](docs/adding-a-format.md) | The simulator function, the registry, validation steps |

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, the tests and how the
generated docs are rebuilt. Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

[Apache-2.0](LICENSE). Not affiliated with Amazon Web Services. "Amazon Textract" is a trademark of Amazon.com, Inc.
or its affiliates; see [NOTICE](NOTICE).
