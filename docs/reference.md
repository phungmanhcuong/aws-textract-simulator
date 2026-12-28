# Reference

## `analyze_document`

```python
analyze_document(document, feature_types=("LAYOUT", "TABLES"), response="async", confidence=99.0,
                 ocr_images=None, filename=None, format=None) -> dict
```

| Argument | Type | Meaning |
|---|---|---|
| `document` | path, `bytes`, binary file object | The `.docx`, PDF or HTML document to read |
| `feature_types` | iterable of `"LAYOUT"`, `"TABLES"`, `"FORMS"` | As boto3 `FeatureTypes`; the default is `LAYOUT` + `TABLES`. Empty gives the DetectDocumentText shape. Any other value raises `ValueError` |
| `response` | `"async"` or `"sync"` | `"async"`: like GetDocumentAnalysis (`JobStatus`, `Page` on every block), all pages in one dict. `"sync"`: like AnalyzeDocument (no `Page` field) |
| `confidence` | float 0-100, or `"realistic"` | The value of every `Confidence` field (default 99.0); `"realistic"` gives each block a value from the real distribution of its block type, the same on every call ([limits](limits.md#confidence)) |
| `ocr_images` | `callable(png_bytes) -> dict` | Returns a Textract response for one image. Used for text inside embedded pictures and for PDF pages (instead of the `[ocr]` extra) without a text layer (rendered at 200 dpi) |
| `filename` | str | Picks the format when `document` is bytes or a file object |
| `format` | `"docx"`, `"pdf"` or `"html"` | Forces a format instead of detecting it |

Raises `UnsupportedFormatError` (a `ValueError`) for an image (PNG, JPEG, TIFF: send those to Textract), an unknown
format, or a PDF with a scanned page and no `ocr_images`.

## Other functions

| Function | Returns |
|---|---|
| `detect_document_text(document, response="async", **kwargs)` | PAGE, LINE and WORD blocks only, with `DetectDocumentTextModelVersion` |
| `analyze_docx(document, ...)` | `analyze_document` with `format="docx"` |
| `paginate(response, max_results=1000)` | A list of responses of at most `max_results` blocks, `NextToken` on all but the last, as GetDocumentAnalysis returns them |
| `supported_formats()` | `{name: (extensions, validation note)}` for every registered format |
| `register_format(FormatSimulator(...))` | Adds a format; see [adding a format](adding-a-format.md) |

## `Simulator` (boto3)

```python
Simulator(strict=False, in_progress=1, s3=None, ocr_images=None, confidence=99.0)
```

Answers every boto3 Textract client in the process (`with Simulator():`, or `start()` / `stop()`), needs the `boto3`
extra. Operations: `AnalyzeDocument`, `DetectDocumentText`, `StartDocumentAnalysis`, `GetDocumentAnalysis`,
`StartDocumentTextDetection`, `GetDocumentTextDetection`. Anything else raises `NotSimulated`.

| Member | Meaning |
|---|---|
| `strict` | `True`: `.docx` and HTML are refused with `UnsupportedDocumentException`, as real Textract refuses them |
| `in_progress` | how many `Get...` calls of a job answer `IN_PROGRESS` first |
| `s3` | the S3 client `S3Object` documents are read with (default: `boto3.client("s3")` at call time) |
| `ocr_images`, `confidence` | passed to `analyze_document` |
| `calls` | `[(operation name, parameters), ...]` |
| `jobs` | the started jobs by `JobId` |
| `fail_next(operation="*", code="ProvisionedThroughputExceededException", message="Provisioned rate exceeded", status=400, times=1)` | make the next call fail |
| `fail_next_job(status="FAILED", message=..., warnings=None)` | make the next started job end `FAILED` or `PARTIAL_SUCCESS` |
| `reset()` | drop jobs, tokens, pending failures and recorded calls |

Errors, as recorded on real Textract (`tests/fixtures/api/real_textract_api.json`):

| Situation | Code | Message |
|---|---|---|
| `FeatureTypes` empty or with an unknown value | `InvalidParameterException` | Request has invalid parameters |
| a document of more than one page in a synchronous call; `.docx`/HTML with `strict=True`; a file that does not parse | `UnsupportedDocumentException` | Request has unsupported document format |
| an S3 object that cannot be read | `InvalidS3ObjectException` | Unable to get object metadata from S3. Check object key, region and/or access permissions. |
| an unknown job id, or an analysis job read with the text-detection call | `InvalidJobIdException` | Request has invalid Job Id |
| a `NextToken` that is not one of the job's | `InvalidParameterException` | Invalid Pagination Token In Request |
| the same `ClientRequestToken` with another request | `IdempotentParameterMismatchException` | (not recorded) |

pytest fixtures (`pytest11` entry point): `textract_simulator` and `textract_client`.

## `view`

`view(response)` takes a response, a list of paged responses, or a list of blocks, and returns `lines`, `words`,
`tables` (each a list of rows of cell text; merged cells repeat their text), `forms` (key text to value text),
`pages`, `blocks`, and `text()`.

## Command line

```bash
textract-simulator FILE [-o OUT.json] [--features LAYOUT,TABLES] [--response async|sync]
                        [--confidence 99.0] [--paginate] [--indent N]
```

| Option | Meaning |
|---|---|
| `-o`, `--output` | Output file; standard output when left out |
| `--features` | Comma list of `LAYOUT`, `TABLES`, `FORMS`; `""` for text only |
| `--response` | `async` (default) or `sync` |
| `--confidence` | Value of every `Confidence` field, or `realistic` |
| `--paginate` | Write a list of 1,000-block GetDocumentAnalysis pages |
| `--indent` | JSON indent |

Exit code 2 with a one-line message for an unsupported format or a wrong option. Scans and pictures
need the `[ocr]` extra; `--get-ocr-model` fetches the larger model for bad ones.

## Blocks returned

| Feature types | Block types |
|---|---|
| always | `PAGE`, `LINE`, `WORD` |
| `TABLES` | `TABLE`, `CELL`, `MERGED_CELL`, `TABLE_TITLE`, `TABLE_FOOTER`, and `SELECTION_ELEMENT` for checkboxes |
| `FORMS` | `KEY_VALUE_SET` (a `KEY` block followed by its `VALUE` block), and `SELECTION_ELEMENT` for every checkbox, also outside tables |
| `LAYOUT` | `LAYOUT_TITLE`, `LAYOUT_SECTION_HEADER`, `LAYOUT_TEXT`, `LAYOUT_LIST`, `LAYOUT_TABLE`, `LAYOUT_KEY_VALUE`, `LAYOUT_FIGURE`, `LAYOUT_HEADER`, `LAYOUT_FOOTER`, `LAYOUT_PAGE_NUMBER` |

Per page the order is the one real responses use: PAGE, all LINEs, all WORDs, SELECTION_ELEMENTs, each TABLE with its
CELLs and MERGED_CELLs, TABLE_TITLE / TABLE_FOOTER, the KEY_VALUE_SET pairs, then the LAYOUT blocks in reading order.

## Top-level keys

| Key | `"async"` | `"sync"` |
|---|---|---|
| `DocumentMetadata` (`Pages`) | yes | yes |
| `JobStatus` (`"SUCCEEDED"`) | yes | no |
| `Blocks` | yes, each with `Page` | yes, without `Page` |
| `AnalyzeDocumentModelVersion` (`"1.0"`), or `DetectDocumentTextModelVersion` with no feature types | yes | yes |
| `ResponseMetadata` | yes | yes |
| `NextToken` | only on pages from `paginate` | no |

## Geometry

Every block has `Geometry.BoundingBox` and `Geometry.Polygon` as fractions of the page, stored as float32 values like
real Textract; WORD blocks also have `RotationAngle` (0.0). How each box is drawn is in
[real Textract findings](real-textract-findings.md#geometry).
