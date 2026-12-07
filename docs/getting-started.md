# Getting started

The Python blocks on this page run in the test suite from the repository root (`tests/test_docs.py`).

## 1. Install

```bash
pip install "aws-textract-simulator[pdf,boto3] @ git+https://github.com/phungmanhcuong/aws-textract-simulator@v0.3.0"
```

Python 3.10 or newer. `.docx` needs only `python-docx`; the `pdf` extra adds `pdfplumber`; the `boto3` extra is for
answering boto3 Textract clients in tests ([testing](testing.md)). Pin a tag so CI runs the same version every time;
the package is not on PyPI yet. No AWS account, no Microsoft Word and no network are needed.

## 2. First call

```python
from textract_simulator import analyze_document

response = analyze_document("examples/invoice.docx")     # LAYOUT + TABLES, shaped like GetDocumentAnalysis
print(response["DocumentMetadata"]["Pages"], len(response["Blocks"]))
```

The result is a plain `dict` with the keys, block order and field order of a real Textract response. Pass a path,
`bytes` or a binary file object; with bytes, name the format with `filename="contract.docx"` or `format="docx"`.

From the command line:

```bash
textract-simulator contract.docx -o contract.json
```

## 3. Pick the response shape

Real Textract has two shapes, and code written for one often breaks on the other.

| You call in production | Ask the simulator for | Difference |
|---|---|---|
| `StartDocumentAnalysis` + `GetDocumentAnalysis` | `analyze_document(doc)` (default, `response="async"`) | `JobStatus`, `Page` on every block |
| `AnalyzeDocument` | `analyze_document(doc, response="sync")` | no `JobStatus`, no `Page` field |
| `DetectDocumentText` / `GetDocumentTextDetection` | `detect_document_text(doc, response=...)` | PAGE, LINE and WORD only |

A real `GetDocumentAnalysis` returns at most 1,000 blocks per call with a `NextToken`. To test that loop:

```python
from textract_simulator import analyze_document, paginate

pages = paginate(analyze_document("examples/invoice.docx"), max_results=100)   # NextToken on all pages but the last
assert all("NextToken" in page for page in pages[:-1]) and "NextToken" not in pages[-1]
```

## 4. Read it in a test, or feed your existing parser

`view()` reads any Textract response (real or simulated) into lines, tables and form fields, with no dependency:

```python
from textract_simulator import analyze_document, view

v = view(analyze_document("examples/invoice.docx", feature_types=("TABLES", "FORMS")))
assert v.pages == 1 and v.tables                     # each table: a list of rows of cell text
print(v.tables[0][0], list(v.forms)[:3])
```

The response also works unchanged with the usual parsers (`amazon-textract-textractor`, `amazon-textract-response-
parser`):

```python
from textractor.parsers import response_parser

document = response_parser.parse(analyze_document("examples/invoice.docx"))
print(len(document.tables), "tables")
```

## 5. Code that calls boto3

If your code calls `boto3.client("textract")` itself, do not change it: start a `Simulator` in the test and the
client is answered from this package. See [testing](testing.md).

## 6. Route every format through one function

Textract reads PDF and images but not `.docx`. One router sends each file to the right place:

```python
import boto3
from textract_simulator import UnsupportedFormatError, analyze_document

def ocr(image_png: bytes) -> dict:                           # one scanned PDF page, or one embedded picture
    return boto3.client("textract").analyze_document(
        Document={"Bytes": image_png}, FeatureTypes=["LAYOUT", "TABLES"])

def analyze(path, real_textract):
    try:
        return analyze_document(path, ocr_images=ocr)        # .docx, PDF (scanned pages go to ocr)
    except UnsupportedFormatError:                           # PNG / JPEG / TIFF: real Textract
        return real_textract(path)

assert analyze("examples/invoice.docx", real_textract=None)["DocumentMetadata"]["Pages"] == 1
```
