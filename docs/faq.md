# FAQ

## Real Textract does not read .docx. Why does the boto3 hook accept it?

So that code written for Textract can take Word files in tests (and in production through `analyze_document`). Use
`Simulator(strict=True)` to get Textract's own refusal instead.

## Can it read images or scanned pages?

Yes, with the `[ocr]` extra: the picture is cleaned, straightened and read on your computer with RapidOCR
([how well](../benchmarks/scans/README.md)). For bad scans fetch the larger model once with
`textract-simulator --get-ocr-model`. Or pass `ocr_images=...` (a function that sends the picture to real Textract, or returns a fixture) to
`analyze_document` or to `Simulator`; without it an image raises `NotSimulated` in the hook and `UnsupportedFormatError`
in `analyze_document`.

## AnalyzeExpense, AnalyzeID, AnalyzeLending?

Yes, with their jobs and output files. On the invented papers of `tools/recorder/papers.py` 474 of 492 fields are the same
as real Textract's; [limits](limits.md) says what was not measured. `sim.field("TOTAL", "$5.00")` sets a field for a test.

## Does it work with aioboto3 / aiobotocore?

No: the hook is on the synchronous botocore client (measured for the SQS simulator of the same family).

## Is the output the same as real Textract for my document?

Close, not identical: [accuracy](accuracy.md) has the measured agreement per block type, and [limits](limits.md) what
is known to differ. Code that reads Textract responses works on both; exact geometry differs.

## How do I make a test fixture without a Word file in the repository?

Build the document in the test with `python-docx` (a dependency already) and pass the bytes.

## Can I use the response with textractor or trp?

Yes: the response has the shape and field order of a real one ([getting started](getting-started.md)).
