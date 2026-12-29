# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Tests
- Every test is a [mockkit](https://github.com/phungmanhcuong/mockkit) story with Given, When and Then, and
  `tests/test_stories.py` keeps it so. S3, SNS and STS are real boto3 clients answered by mockkit stubs over HTTP
  (`tests/aws_facts.py`, `tests/mocks/`) in place of eight hand-made clients and botocore's `Stubber`.
- mockkit 0.10.0. The held-out API calls may differ from real Textract in one case (a `.docx` is read), no longer in four.

### Documentation
- Every number measured again with version 0.4.0: agreement on 218 PDFs (403 pages) in place of 145, the benchmark's 17
  rounds, the last held-out rounds, HTML, scans, speed, and the simulator's column in the comparison with other parsers,
  which was still that of round 14.
- The reference has the arguments, options, block types and members added in 0.4.0.

## [0.4.0] - 2026-12-28

### Added
- 424 calls recorded on real Textract (`tools/recorder`, `tests/fixtures/api/recorded`), replayed by
  `tests/test_recorded.py`: limits, broken and locked files, queries, adapters, tokens, S3 output, paging.
- `OutputConfig`: results are written to S3, with the names and fields of real result files.
- `Simulator(sns=, kms=, job_limit=, retries=, clock=)`: completion messages published to SNS, keys checked, a limit of open
  jobs, the client's own retries, and a clock (a JobId ends after 7 days).
- Every parameter is checked against the lengths, patterns and values of the API description.

- **Scans and photos**: PNG, JPEG, TIFF and scanned PDF pages are read on your computer with the `[ocr]` extra (RapidOCR):
  even light, show-through and specks removed, tilt, quarter turns and camera angles straightened, then rulings, shading,
  bullets and checkboxes found, and laid out by the PDF rules. Boxes are given on the picture as it came.
  `textract-simulator --get-ocr-model` fetches a larger model for bad scans.
- **QUERIES**: questions are answered from labels, tables, headings and sentences of the page; aliases, pages, limits and the
  failure of a job with too many questions as recorded. `sim.answer(question, text)` sets an answer; `view().answers`;
  `--ask` on the command line. On 156 questions ([benchmarks/questions](benchmarks/questions/README.md)) about as good as
  real Textract.
- **SIGNATURES**: drawn, pasted, scanned and photographed signatures; `view().signatures`.
- **AnalyzeExpense, AnalyzeID, AnalyzeLending** and their jobs: vendor, receiver, addresses taken apart, dates, totals with
  currency, line items; the 21 fields of licences and passports; 35 kinds of loan paper, their fields, the summary and
  the split PDFs in S3. `sim.field(name, text)` sets a field.
- **Adapters, tags and Textract Insights**: every operation of boto3 (38) now has a simulator. Blueprints, projects, versions,
  jobs with their files in S3 (JSON, Markdown, HTML, text, CSV), the 35 public blueprints, splitting, masked sensitive data.
- `benchmarks/scans`: scans of 17 qualities with known content, scored against real Textract.

### Improved
- PDF tables marked by horizontal lines only, or by one line under the header; headers in two rows; section rows; tables beside
  text. Form fields without a colon: by a box or line to write in, or by another style. On 14 documents nobody had seen
  ([round 17](benchmarks/docx_vs_pdf_textract/round17/HOLDOUT.md)): right table shape 68% -> 84% (real Textract 100%), cells
  80% -> 87% (91%), form fields 83% -> 86% (100%); after that round was used for further work the same documents give 96%,
  89% and 99%.
- Text columns whose lines are not level, wrapped list items, headings over three lines, labels glued to their values, labels of checkboxes
  that stand below each other.

### Changed
- An image is refused only without the `[ocr]` extra; `UnsupportedFormatError` names what to install.
- Answers that the recordings showed to be wrong: `Bytes` together with `S3Object` is accepted; an unreadable document
  fails the job with `INVALID_IMAGE_TYPE`, `INVALID_DOCUMENT_TYPE` or `PASSWORD_PROTECTED_DOCUMENT`; an empty
  `DocumentLocation` has its own message; an unknown adapter is `AccessDeniedException`.
- The operations moved from `hook.py` to `textract_simulator/api/`.

## [0.3.2] - 2026-12-23

### Fixed
- A PDF read through boto3 without `pdfplumber` installed raises the `ImportError` that says what to install. It was
  answered with `UnsupportedDocumentException`, as if the file were at fault.
- The tests run without `pdfplumber`: the ones that need it are skipped, one ended in an error.
- [Limits](docs/limits.md): `NotificationChannel` messages are kept in `sim.notifications` (it said ignored); `KMSKeyId`.

### Changed
- The CSS, `font`, `@page size`, dot-leader, length and summary-row parsers no longer backtrack: a style sheet or
  cell with a very long run of blanks, digits or dots is read in linear time (20,000 characters took 0.4 to 5.5 s
  per pattern). Results are unchanged. `formats.pdf.layout.LEADER` (a compiled pattern) is now `LEADER_CHARS`.
- The `textract_client` fixture takes its dummy credentials from the environment `textract_simulator` sets.
- `tools/record_textract_api.py` and `tools/record_textract_holdout.py` pass `ExpectedBucketOwner` (the caller's
  account, from STS) on every S3 call that accepts it.

## [0.3.1] - 2026-12-07

### Fixed
- From a held-out file Gemini wrote for the boto3 hook, recorded on real Textract and scored once on 0.3.0 (18 of
  29 cases agreed; now 25 of 29, `tests/test_holdout.py`): QUERIES without QueriesConfig, or QueriesConfig without
  QUERIES, is `InvalidParameterException` "QueriesConfig must be used with QUERIES FeatureType." (it was refused as
  not simulated, or accepted); an empty `Document` has its own message; an S3 location without a name is "Document
  Location parameter must contain valid bucket/name values"; a JobTag or ClientRequestToken outside its pattern is
  refused; a reused token with other parameters says "Request has invalid Client token". The four cases that still
  differ are by design (`.docx` is read unless `strict=True`; SIGNATURES and QUERIES are not simulated).

## [0.3.0] - 2026-12-07

### Added
- `Simulator`: answers boto3 Textract clients (`AnalyzeDocument`, `DetectDocumentText`, the asynchronous Start/Get
  pairs with S3 documents, polling, paging, idempotent tokens), with the error codes and messages recorded on real
  Textract (`tests/fixtures/api/real_textract_api.json`); synchronous calls refuse documents of more than one page, as
  Textract does; `strict=True` refuses `.docx` and HTML as Textract does; `fail_next`, `fail_next_job`, `reset`.
- `view()`: lines, words, tables and form fields of any Textract response, for assertions.
- pytest fixtures `textract_simulator` and `textract_client` (`pytest11` entry point); the `boto3` extra.
- Docs: [testing](docs/testing.md), [migrating](docs/migrating.md), [FAQ](docs/faq.md); getting started runs as copied
  (it used files that were not in the repository).

- From the Gemini review of the plan (checked in the code): `Document` with neither or both of `Bytes` and `S3Object`
  is `InvalidParameterException`; a PDF of more than one page is refused before it is read (a scanned page no longer
  decides the answer); `strict=True` refuses at `Start*` too; `MaxResults` above 1,000 gives 1,000; `AdaptersConfig`
  and `HumanLoopConfig` raise `NotSimulated`; `sim.notifications` holds what Textract would publish to a job's
  `NotificationChannel`; `view()` fills MERGED_CELL spans and keeps every form pair in `form_pairs`.

### Fixed (from the Gemini review of the 0.3.0 diff, each checked in the code)
- Pages of a job: a `NextToken` holds its position, so `MaxResults` may change between pages; PDF pages are counted
  with pdfplumber when installed (compressed object streams); a job with `in_progress=0` publishes its notification at
  once (with a `Timestamp`); a queued `fail_next_job` outcome is kept when a start fails; the same token with
  `FeatureTypes` in another order is the same request; `view()` takes any iterable and blocks without `Text`.

### Changed
- `docs/adding-a-format.md`: the `simulate()` contract includes FORMS and the confidence placeholder.

## [0.2.0] - 2026-12-05

Form fields, HTML input, realistic confidence, more fonts, and a comparison with 14 other parsers. A second held-out
round (21 new documents, code frozen first) is in the [benchmark](docs/benchmark.md#second-held-out-round-round-15):
the `.docx` and HTML simulators match or beat real Textract on structure; the PDF simulator is behind on lists and
form fields on pages set in columns.

### Added
- **`FORMS` feature type**: `KEY_VALUE_SET` blocks (label and value, blanks to fill in, checkboxes with their labels)
  and the checkboxes outside tables, for `.docx` and PDF. The rules come from real Textract FORMS responses for 39
  form pages kept in `benchmarks/forms/seed`. The default feature types stay `LAYOUT` + `TABLES`.
- **HTML input** (`.html`, `.htm`): the page becomes a Word document in memory and is laid out by the `.docx`
  simulator. Text and structure against ground truth on 35 HTML documents: cells 99.9%, tables, headings and lists
  100%; positions are approximate and 6 of 35 documents get another page count ([limits](docs/limits.md#html)).
- Measured WORD box heights for Arial, Times New Roman and Aptos (`tools/fit_ink.py`, specimen pages in
  `tests/fixtures/fonts`); Arial and Times New Roman widths confirmed against Word's PDF (no character off by more
  than 0.6% of an em).
- `confidence="realistic"` (CLI `--confidence realistic`): a Confidence per block from the distribution real Textract
  shows for that block type, fitted by `tools/fit_confidence.py` on the real responses in the repository.
- `tools/forms_report.py`: agreement with the real FORMS responses; form-field measures in the benchmark scorer.
- `benchmarks/competitors` and [docs/comparison.md](docs/comparison.md): 14 other open-source parsers scored on the
  benchmark documents with the benchmark's scorer.
- Benchmark rounds 13 and 14: 20 form documents (Word, ReportLab, Chrome, PyMuPDF) with ground-truth fields; round 15:
  a held-out round of 21 documents.
- Documentation set: [getting started](docs/getting-started.md), [reference](docs/reference.md),
  [how it works](docs/how-it-works.md), [accuracy](docs/accuracy.md), [benchmark](docs/benchmark.md),
  [limits](docs/limits.md); this changelog, `CONTRIBUTING.md` and `SECURITY.md`.
- `tools/gen_docs.py` writes the accuracy page and its chart from measured numbers (`docs/data/agreement.json`);
  `tests/test_docs.py` fails on a stale generated page, a broken link, or a README example that no longer runs.
- `examples/quickstart.py`, the example the README shows.

### Fixed
- `.docx`: a "~" or "}" in bold Times New Roman (or another serif font set with Times metrics) raised `IndexError`.
  The bold Times width table was two entries short, so every bold serif width from "O" on was another character's.
  The table now equals the widths Word writes to its PDF (95 of 95 characters).
- `.docx`: Aptos, the default font of Word 365, has measured character widths and line height (it used Helvetica
  x 0.95; WORD boxes with IoU of 0.75 against real output on a specimen page: 24.5% before, 87.1% now).
- PDF: text columns with bulleted lists are no longer read as a borderless table; a page-length rule between two
  text columns no longer joins heading rules and a table into one grid; a table ruled with horizontal lines only
  keeps its rows when they are far apart; the first word of a two-word header over right-aligned figures is no
  longer a column of its own. Each was found where another parser scored higher ([comparison](docs/comparison.md)):
  12 per-document measures better and none worse on 135 PDFs.
- PDF: form fields set in two columns ("Label: value" beside "Label: value") and checkbox options set in columns are
  not tables (as in real output, 4 of 4 documents).

### Changed
- README shortened to an overview; the benchmark tables moved to the docs pages.
- CI runs `ruff check` and Python 3.10, 3.13 and 3.14.

## [0.1.0] - 2026-12-02

First public version.

### Added
- `.docx` simulator: the document is laid out the way Microsoft Word prints it (line breaking with measured font
  widths, Word's spacing and pagination rules) and returned as Textract blocks for `LAYOUT` and `TABLES`.
- PDF simulator (`[pdf]` extra): words from the text layer; tables, columns, headings, lists, checkboxes, page headers
  and footers inferred from the page layout; pages without a text layer go to the caller's `ocr_images` function.
- `analyze_document`, `detect_document_text`, `analyze_docx`, `paginate`, and the `textract-simulator` command.
- Response shapes of both the synchronous (AnalyzeDocument) and asynchronous (GetDocumentAnalysis) operations, with
  the field order, block order and float32 geometry of real responses.
- Format registry (`register_format`) so other formats can be added.
- Validation against real Amazon Textract output: 10 `.docx` documents (27 pages) and 145 PDFs (278 pages) from five
  PDF producers, kept as test fixtures.
- Benchmark against "convert to PDF, then call Textract" over 12 rounds of generated documents, the last one held out.

[Unreleased]: https://github.com/phungmanhcuong/aws-textract-simulator/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/phungmanhcuong/aws-textract-simulator/compare/4c6dda2...v0.2.0
[0.1.0]: https://github.com/phungmanhcuong/aws-textract-simulator/commits/4c6dda2
