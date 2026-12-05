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
| `ocr_images` | `callable(png_bytes) -> dict` | Returns a Textract response for one image. Used for text inside embedded pictures and for PDF pages without a text layer (rendered at 200 dpi) |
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

Exit code 2 with a one-line message for an unsupported format or a wrong option. The command has no OCR function, so a
PDF with scanned pages is refused.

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
