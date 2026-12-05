# Getting started

## 1. Install

```bash
pip install "aws-textract-simulator[pdf] @ git+https://github.com/phungmanhcuong/aws-textract-simulator"
```

Python 3.10 or newer. `.docx` needs only `python-docx`; the `pdf` extra adds `pdfplumber`. No AWS account, no
Microsoft Word and no network are needed.

## 2. First call

```python
from textract_simulator import analyze_document

response = analyze_document("contract.docx")            # LAYOUT + TABLES, shaped like GetDocumentAnalysis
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

pages = paginate(analyze_document("long_report.docx"))   # list of responses; NextToken on all but the last
```

## 4. Feed your existing parser

The response works unchanged with the usual parsers:

```python
from textractor.parsers import response_parser            # amazon-textract-textractor
from trp import Document                                  # amazon-textract-response-parser

document = response_parser.parse(response)
print(document.tables[0].to_pandas())

doc = Document(response)
print(doc.pages[0].tables[0].rows[0].cells[0].text)
```

## 5. Route every format through one function

Textract reads PDF and images but not `.docx`. One router sends each file to the right place:

```python
import boto3
from textract_simulator import UnsupportedFormatError, analyze_document

def analyze(path):
    try:
        return analyze_document(path, ocr_images=ocr)        # .docx, PDF (scanned pages go to ocr)
    except UnsupportedFormatError:                           # PNG / JPEG / TIFF: real Textract
        return analyze_with_textract(path)                   # your existing call

def ocr(image_png: bytes) -> dict:                           # one scanned PDF page, or one embedded picture
    return boto3.client("textract").analyze_document(
        Document={"Bytes": image_png}, FeatureTypes=["LAYOUT", "TABLES"])
```

> [!NOTE]
> Without `ocr_images`, text inside embedded pictures is skipped, and a PDF that has a page without a text layer
> raises `UnsupportedFormatError`. Nothing is sent anywhere unless you pass the function.

## Next

- Every argument and block type: [reference](reference.md).
- How close the output is to real Textract: [accuracy](accuracy.md).
- What is not simulated: [limits](limits.md).
