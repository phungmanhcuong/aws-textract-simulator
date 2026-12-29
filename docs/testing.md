# Testing code that calls Textract

Your code calls `boto3.client("textract")`; your tests start a `Simulator`, and the client is answered from this
package: no AWS account, no network, no cost. Every block below runs in the test suite from the repository root.

```bash
pip install "aws-textract-simulator[pdf,boto3] @ git+https://github.com/phungmanhcuong/aws-textract-simulator@v0.4.0"
```

## A synchronous call

```python
import boto3
from textract_simulator import Simulator, view

def invoice_lines(document: bytes) -> list:
    """The code under test."""
    out = boto3.client("textract", region_name="us-east-1").analyze_document(
        Document={"Bytes": document}, FeatureTypes=["TABLES"])
    return view(out).tables[0]

with Simulator():
    rows = invoice_lines(open("examples/invoice.docx", "rb").read())
    assert rows and all(isinstance(cell, str) for cell in rows[0])
```

`AnalyzeDocument` and `DetectDocumentText` take one page, as on Textract: a longer document is
`UnsupportedDocumentException` (recorded), and your code must use the asynchronous calls for it.

## The asynchronous calls, with S3 and polling

`StartDocumentAnalysis` reads the document from S3 through a boto3 S3 client. With
[aws-s3-simulator](https://github.com/phungmanhcuong/aws-s3-simulator) running, that is an in-memory bucket too:

```python
import time

import boto3
from textract_simulator import Simulator, view

def extract(bucket: str, key: str) -> list:
    """The code under test: start, poll, read every page of the result."""
    textract = boto3.client("textract", region_name="us-east-1")
    job = textract.start_document_analysis(DocumentLocation={"S3Object": {"Bucket": bucket, "Name": key}},
                                           FeatureTypes=["TABLES", "LAYOUT"])["JobId"]
    while (page := textract.get_document_analysis(JobId=job, MaxResults=100))["JobStatus"] == "IN_PROGRESS":
        time.sleep(0)                                          # real code waits here
    pages = [page]
    while "NextToken" in pages[-1]:
        pages.append(textract.get_document_analysis(JobId=job, MaxResults=100, NextToken=pages[-1]["NextToken"]))
    return pages

class OneObject:                                               # any object with get_object(Bucket=, Key=)
    def get_object(self, Bucket, Key, **kw):
        import io
        return {"Body": io.BytesIO(open("examples/invoice.docx", "rb").read())}

with Simulator(s3=OneObject()) as sim:
    pages = extract("docs", "invoice.docx")
    assert len(pages) > 1 and view(pages).tables
    assert [name for name, _ in sim.calls][:3] == ["StartDocumentAnalysis", "GetDocumentAnalysis", "GetDocumentAnalysis"]
```

The first `Get...` of a job answers `IN_PROGRESS` (`Simulator(in_progress=0)` skips that), then the result in pages of
`MaxResults` blocks (1,000 by default) with `NextToken`, as on Textract. A missing S3 object is
`InvalidS3ObjectException`, an unknown or wrong-kind job id `InvalidJobIdException`, a bad token `InvalidParameterException`
("Invalid Pagination Token In Request"), all as recorded. The same `ClientRequestToken` with the same request gives the
same job.

## Failures

```python
import boto3
from textract_simulator import Simulator

with Simulator(in_progress=0) as sim:
    textract = boto3.client("textract", region_name="us-east-1")
    sim.fail_next("AnalyzeDocument")                           # ProvisionedThroughputExceededException, once
    try:
        textract.analyze_document(Document={"Bytes": b"x"}, FeatureTypes=["TABLES"])
    except textract.exceptions.ProvisionedThroughputExceededException:
        pass
    sim.fail_next_job("FAILED", "Unable to process the document.")
    class Doc:
        def get_object(self, **kw):
            import io
            return {"Body": io.BytesIO(open("examples/invoice.docx", "rb").read())}
    sim.s3 = Doc()
    job = textract.start_document_text_detection(DocumentLocation={"S3Object": {"Bucket": "b-1", "Name": "x"}})
    assert textract.get_document_text_detection(JobId=job["JobId"])["JobStatus"] == "FAILED"
```

`fail_next_job("PARTIAL_SUCCESS", message, warnings)` gives a result with a status message and `Warnings`.

## Questions and signatures

```python
import boto3
from textract_simulator import Simulator, view

with Simulator() as sim:
    sim.answer("Is the invoice paid?", "yes")                  # an answer the page does not give
    textract = boto3.client("textract", region_name="us-east-1")
    out = view(textract.analyze_document(
        Document={"Bytes": open("examples/invoice.docx", "rb").read()}, FeatureTypes=["QUERIES", "SIGNATURES"],
        QueriesConfig={"Queries": [{"Text": "What is the invoice number?", "Alias": "NUMBER"}, {"Text": "Is the invoice paid?"}]}))
    assert out.answers["NUMBER"].startswith("INV-") and out.answers["Is the invoice paid?"] == "yes"
    assert out.signatures == []
```

Without `sim.answer` the answer is looked for on the page.

## Invoices, identity papers, loan papers

```python
import boto3
from textract_simulator import Simulator

with Simulator() as sim:
    sim.field("PO_NUMBER", "PO-77")                            # a field a test needs
    textract = boto3.client("textract", region_name="us-east-1")
    invoice = textract.analyze_expense(Document={"Bytes": open("examples/invoice.docx", "rb").read()})["ExpenseDocuments"][0]
    fields = {f["Type"]["Text"]: f["ValueDetection"]["Text"] for f in invoice["SummaryFields"]}
    assert fields["TOTAL"].startswith("$") and fields["PO_NUMBER"] == "PO-77"
    assert invoice["LineItemGroups"][0]["LineItems"]
```

`analyze_id` and the expense and lending jobs work the same way.

## Textract Insights

Give the simulator an S3 client (a real one, or one of another simulator): it reads the document there and writes the
result files there. `sim.answer("summary", "...")` and `sim.field("InvoiceNumber", "...")` set what a language model would
have written on AWS.

```mermaid
flowchart LR
    B[create_blueprint] --> P[create_project]
    P --> S[start_document_insights]
    I[(S3: document)] --> S
    S --> G[get_document_insights]
    S --> O[(S3: job_metadata.json, extraction/, custom/)]
```

## pytest

Installing the package registers two fixtures: `textract_simulator` (a started `Simulator`; dummy AWS credentials and
region us-east-1 in the environment for the test) and `textract_client`.

```python
def test_text_is_read(textract_client, textract_simulator):
    out = textract_client.detect_document_text(Document={"Bytes": open("examples/invoice.docx", "rb").read()})
    assert any(b["BlockType"] == "LINE" for b in out["Blocks"])
```

## Strict mode

By default the hook accepts `.docx` and HTML, which real Textract refuses: that is the point of this package.
`Simulator(strict=True)` refuses them with `UnsupportedDocumentException`, as Textract does (recorded), and accepts
PDF only: use it to test that code never sends a Word file to Textract.
