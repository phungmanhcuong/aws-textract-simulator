# What real Amazon Textract returns for Word documents

Everything the simulator does was checked against real Amazon Textract output: AnalyzeDocument with
`FeatureTypes=["LAYOUT","TABLES"]` on the PDF that Microsoft Word exports from each fixture document (one synchronous
call per page, 27 pages), plus one asynchronous StartDocumentAnalysis / GetDocumentAnalysis job on a 4-page PDF. The
raw responses are in [`tests/fixtures/docx/real/`](../tests/fixtures/docx/real), the PDFs in
[`tests/fixtures/docx/pdf/`](../tests/fixtures/docx/pdf).

Where documentation (or earlier assumptions) disagreed with the real output, the real output won. The "Evidence"
column counts the real cases seen.

## Response shape

| Real behaviour | Evidence |
|---|---|
| Synchronous AnalyzeDocument blocks carry **no** `Page` field (the API reference says `Page` is returned by synchronous and asynchronous operations) | 27 of 27 sync responses |
| Asynchronous GetDocumentAnalysis: top-level `DocumentMetadata`, `JobStatus`, `NextToken`, `Blocks`, `AnalyzeDocumentModelVersion`; `Page` on every block; pages of 1,000 blocks split mid-page; `NextToken` absent on the last page | async job: parts of 1,000 + 544 blocks |
| Per page: PAGE, all LINEs, all WORDs, SELECTION_ELEMENTs, then each TABLE with its CELLs and MERGED_CELLs, then TABLE_TITLE / TABLE_FOOTER, then LAYOUT_* in reading order | all 31 real page responses (27 sync, 4 async) |
| PAGE children: LINE, TABLE and LAYOUT_* ids (list items included); WORD, CELL, SELECTION_ELEMENT and TABLE_TITLE are not page children | all pages |
| Field names and their order per block type | 18,088 of 18,088 simulated blocks (sync and async) have a field sequence seen in the real responses |
| `AnalyzeDocumentModelVersion` is `"1.0"`; WORD has `TextType: "PRINTED"`; PAGE has no `Confidence` | all responses |

## Requests, errors and jobs

Recorded on 2026-12-28 in us-east-1 with `tools/recorder` (173 calls, `tests/fixtures/api/recorded/core.json`; with the other
families 424). Every expectation was written down before the first run; 34 of them were wrong. What the documentation does not say, or says
differently:

| Real behaviour | Case |
|---|---|
| `Bytes` and `S3Object` in one call: accepted, the bytes are read | `document_both_differ` |
| A `.docx`, a GIF or a broken file is accepted by `Start...`; the job then ends `FAILED` with `INVALID_IMAGE_TYPE`, a broken PDF with `INVALID_DOCUMENT_TYPE`, a locked one with `PASSWORD_PROTECTED_DOCUMENT` | `job_*_result` |
| More than 10 MB as bytes is `InvalidParameterException`; the same file from S3 is `DocumentTooLargeException` | `detect_pdf_10mb_plus`, `detect_s3_pdf_10mb_plus` |
| A PDF page of 41 inches and a PNG 10,001 pixels wide are read (documented limits: 40 inches, 10,000 pixels); a page of 126 inches is refused | `detect_pdf_41in`, `detect_png_10001`, `detect_pdf_126in` |
| A PNG of 10 x 10 pixels gives an empty page, no error | `detect_png_tiny` |
| `KMSKeyId` is checked even without `OutputConfig` | `start_kms_without_output` |
| A `NotificationChannel` that does not exist is accepted at the start | `start_channel_unknown` |
| `OutputConfig` writes `<prefix>/<JobId>/.s3_access_check` (16 bytes) and `1`, `2`, ...; without a prefix the folder is `textract_output`; slashes in the prefix are kept as they are | `_output_files` |
| A result file holds every field of the API in alphabetical order, `null` where a block has none, and two fields boto3 does not know (`Hint`, `PageClassification`) | `core/output_file.json` |
| The same alias for two queries, and the same page twice, are accepted | `queries_same_alias_twice`, `queries_pages_twice` |
| An unknown adapter is `AccessDeniedException` | `adapters_unknown` |

## Reading the text

| Real behaviour | Evidence |
|---|---|
| "•" bullet glyphs of Word lists are not WORDs; number labels ("1.", "4.") are | 19 of 19 bullets |
| Em and en dashes come back as "-" | 40 of 40 |
| Curly quotes come back as straight quotes | 31 of 31 |
| A lone "&#124;" between text is not a WORD and splits the LINE there | 8 of 8 |
| Runs of underscores (signature lines) are not WORDs | 8 of 8 |
| A footnote reference number is its own WORD ("cycle." "1") | 1 of 1 |
| Word breaks lines after a hyphen, and Textract then returns two WORDs ("climate-" "controlled") | newsletter |
| LINEs and WORDs run top to bottom by visual row across the whole page: two text columns interleave line by line (layout blocks keep column order) | newsletter |
| OCR slips that no rule can predict: "SOW" read as "sow", "IoT" as "loT", a phone number "(206) 555-0148" as one WORD | contract, financial report, HR form |

## Layout

| Real behaviour | Evidence |
|---|---|
| A document without a Title style: the first heading-like line of page 1 is LAYOUT_TITLE | 5 of 5 documents |
| Heading styles and short one-line bold paragraphs are LAYOUT_SECTION_HEADER | 33 of 33 real section headers |
| Stacked form-field lines (a bold label of at most three words ending in ":" and a plain value, e.g. "Start Date: April 1, 2025") form ONE block: LAYOUT_KEY_VALUE when the group holds a "____" blank to fill in, else one LAYOUT_TEXT; longer or plain labels ("Prepared by: Jane Doe") stay separate LAYOUT_TEXT paragraphs | all 11 pairs real Textract joined are such lines; 5 of 5 other label pairs kept apart; 3 of 3 LAYOUT_KEY_VALUE blocks |
| A table whose cells hold "____" blanks (a signature block) is laid out as section headers (bold party names) plus one LAYOUT_KEY_VALUE block, not LAYOUT_TABLE (the TABLE block stays) | contract |
| Caption-style paragraphs are LAYOUT_TEXT | 4 of 4 |
| Numbered / bulleted paragraphs: LAYOUT_LIST whose children are one LAYOUT_TEXT per item | all lists |
| Page header / footer paragraphs: LAYOUT_HEADER / LAYOUT_FOOTER, "Page 3" or "Page 3 of 10" LAYOUT_PAGE_NUMBER; footnotes at the page bottom LAYOUT_FOOTER | all pages with them |
| Model decisions not predictable from the .docx: a lone line on a page called LAYOUT_HEADER; a running header called LAYOUT_TITLE on page 2 | s2 pages 3-4, s1 page 2 |

## Tables

| Real behaviour | Evidence |
|---|---|
| A table that continues on the next page is one TABLE per page; Word's repeated header row appears again | 2 of 2 |
| A CELL for every grid position; a merged region is a MERGED_CELL over its CELLs; words go to the CELL under them | all tables |
| Checkboxes in cells are SELECTION_ELEMENT children of the CELL, also with TABLES alone (no FORMS) | 88 of 88 |
| TABLE_TITLE: an embedded title row (one cell across all columns), else the caption directly above, else the nearest heading above with at most one paragraph between; a caption below a table is not a title | rule right for 15 of 18 tables |
| TABLE_FOOTER: a "Source:" / "Note:" paragraph directly below | rule right for 14 of 18 tables |
| Full-width rows inside a table carry no TABLE_SECTION_TITLE / TABLE_FOOTER entity | 0 of 3 |
| STRUCTURED_TABLE vs SEMI_STRUCTURED_TABLE follows the presence of a column-header row | 15 of 18 tables |
| One Word table split into two TABLEs; a nested table read as extra rows; a bold first row not taken as header while a plain one was | HR form, s2, s4: model decisions |

## Geometry

| Real behaviour | Evidence |
|---|---|
| Every coordinate is a float32 value | 127,980 of 127,980 values |
| WORD Geometry is `BoundingBox`, `Polygon`, `RotationAngle` (0.0); every other block has `BoundingBox`, `Polygon` only | 7,568 of 7,568 WORDs (sync and async); 0 of 3,097 other blocks |
| Polygon: the four box corners (top-left, top-right, bottom-right, bottom-left) | corner offset at most 0.00004 (PAGE 0.00018) |
| PAGE box is (0, 0, 1, 1) | 30 of 31 real page responses (27 sync, 4 async); contract page 4 has Top 0.0072, Height 0.9908 (not predictable) |
| A WORD box hugs the ink: its top follows the tallest glyph (capitals, digits, ascenders; i/j dot; "t"; x-height; punctuation only) and its bottom the lowest (baseline; comma; descender) | fitted on 6,607 matched WORDs, Calibri and Cambria; 2-fold cross-validation by document: height error 0.0024 → 0.0003 and 0.0022 → 0.0006 of the page |
| A LINE box is the union of its WORD boxes | 1,255 of 1,255 |
| TABLE and MERGED_CELL boxes are the union of their CELLs; a CELL box is its grid cell, not its text | TABLE 13 of 18 exact, all within 0.0002; MERGED_CELL 8 of 16 exact, all within 0.0002 |
| A text layout block covers its LINEs (within 0.33 pt per edge) and the printed marks that are not WORDs: the bullet of a list item, the "____" runs of a key/value block | 19 of 19 list items start at the bullet (about 18 pt left of the text); 3 of 3 key/value blocks end where the "____" run ends (480.6 vs 480.6, 472.2 vs 471.9, 473.8 vs 473.3 pt) |
| A checkbox box is the ink of its glyph: plain ☐/☒ print in Segoe UI Symbol (advance 0.861 em; box 0.07 em right of the glyph origin, top 0.72 em above the baseline, 0.70 x 0.70 em); content-control checkboxes in MS Gothic (advance 1.0 em; 0.12 em, 0.74 em, 0.71 x 0.70 em) | 88 of 88, measured against the glyph positions in Word's PDF |
| Coordinates follow the PDF closely but not exactly: on s2 page 2 the real row pitch is 15.07 pt where Word's PDF has 15.12 pt (0.3%, up to about 1.7 pt by the page bottom; not predictable). An earlier version of this table put a 3-4 pt offset down to this; most of it was the simulator's own MS Gothic checkbox rows, 0.37 pt too tall (fixed) | s2 pages 1-2, 70 rows |

## How Word lays the page out (needed for positions and page breaks)

Measured against Word for Mac's own PDF export and the real Textract word boxes:

- spacing between paragraphs is the larger of space after and space before, not the sum (12 of 12 test pairs, in
  compatibility modes 14 and 15; ISO/IEC 29500 17.3.1.33);
- widow/orphan control is on unless a style switches it off (ISO/IEC 29500 17.3.1.44);
- "multiple" line spacing adds its extra space below the text and does not stretch inline pictures;
- table rows add their horizontal border width; in compatibility mode below 15 a table's edge sits one cell margin
  left of the text margin, in mode 15 at the margin;
- repeating header rows are never left alone at the bottom of a page;
- a document ending with a table gets an empty final paragraph (it can start a page of its own);
- an empty paragraph that only carries a continuous section break takes no height;
- the empty paragraph after a nested table in a cell takes no height;
- paragraph borders take their width plus their spacing;
- table columns follow the cells' own widths (w:tcW) when the table grid is clearly not their layout (files written
  by python-docx keep a default grid). In a probe, Word put the columns at +75/+225 pt, as the cells say, not at
  the grid's +150/+300 pt. The grid stays when it is within 2% of the cells, as in files Word saved, or when a nested
  table's cells do not fit its cell;
- a header taller than the space above the top margin pushes the body down, and a tall footer pulls the page bottom up
  (probe with 1-, 4- and 8-line headers and footers: 48, 45 and 37 lines a page, as in Word); a line or table row must
  end within the page body, with no tolerance;
- a line holding a checkbox glyph is as tall as the largest ascent plus the largest descent of its fonts. Text has
  0.95 em ascent. Segoe UI Symbol (plain ☐/☒) has 1.082 em ascent and 0.247 em descent; MS Gothic (content controls)
  has 1.038 and 0.258. These were fitted to 4 measured row pitches: 15.36 / 14.88 pt with Calibri and 15.12 / 14.76 pt
  with Cambria, each less a 0.5 pt border;
- line heights (single spacing, em): Calibri 1.22, Cambria 1.17, Symbol 1.262, Aptos 1.2174; Arial and Times New
  Roman 1.15 (Word's PDF alternates lines of 12.48 and 12.72 pt at 11 pt, 12.65 pt on average; with 1.1522, the
  median pitch over the PDF's own font size, WORD boxes with IoU of 0.75 fell from 93.9% to 89.8%);
- character widths: Calibri measured from Word's PDFs (`tools/measure_font_widths.py`) and scaled by 0.995, a factor
  fitted on the real line breaks (92.2% → 94.8% identical lines); Cambria from Times metrics x 1.09 (fitted);
  Arial = Helvetica metrics.

## PDF input

The PDF simulator reads words from the text layer, so it has no OCR slips. Its structure rules come from real
AnalyzeDocument output for the same PDFs: 30 Word PDFs (64 pages) to build them, then round 3 of the benchmark (10 new
PDFs, 5 of them made by ReportLab) to test them once.

| PDF content | Real behaviour | Evidence |
|---|---|---|
| Word's PDFs | untagged (no structure tree), so the structure has to come from the layout | 30 of 30 |
| Table borders | Word draws some cell borders as pieces with gaps of about 3 pt, starting up to 2.7 pt off the row line; they still form one grid | development set |
| Borderless label/value table | LAYOUT_TEXT blocks of stacked label/value pairs, not LAYOUT_TABLE; a borderless table of data is LAYOUT_TABLE | development set |
| Signature table (cells with "____" lines) | no column-header row, even when the first row is bold | 2 of 2, then 1 of 1 in round 3 (the other was not returned as a table) |
| Numbered heading ("1. Executive Summary") | SECTION_HEADER, not a list item | 4 of 4 |
| Text at the top or bottom of a page, by position alone | page header or footer only on a one-page document or on page 1; on later pages only text that repeats | development set |
| Running footer on a landscape page | found by its distance from the page edge, as on portrait pages | development set |
| Table title | the heading above plus an intro paragraph between it and the table; none under the document title; a table at the top of a page takes the page header | development set |
| Company name above the title (ReportLab) | LAYOUT_HEADER | 1 document; not modelled |

What ReportLab's PDFs needed (round 3, fixed after the run):
- its checkbox squares are filled white;
- it writes "•" as a code that the standard encoding leaves undefined;
- figures in a borderless table are right-aligned;
- its titles may wrap onto two lines.

## Agreement now

`python tools/real_report.py` over the 10 fixture documents (27 pages): page count 10 of 10; words 98.2%; lines 96.3%;
layout classes 94.7% (93.9% before the comparison counted a tie between real blocks with the same text, such as a
one-item list and its item, for the block of the same class); table shape 77.8%; table type 83.3%; table title 83.3%; table footer 77.8%; cell text 84.2%; cell
entity types 96.6%; selection elements 100%.

Boxes of matched blocks, mean |difference| in points on the 612 x 792 page, and the share whose intersection over union
(IoU) with the real box reaches 0.5 / 0.75. "First" is the fixed font-size band (0.75 em above to 0.20 em below the
baseline) and the 0.8 em checkbox square of the first version:

| Block | n | Left | Top | Width | Height | IoU ≥ 0.5 | IoU ≥ 0.75 | IoU ≥ 0.75 first |
|---|---|---|---|---|---|---|---|---|
| WORD | 6,607 | 1.85 | 0.64 (first 1.25) | 0.40 | 0.18 (first 1.82) | 92.4% | 85.6% | 46.5% |
| LINE | 1,209 | 0.33 | 1.02 (first 1.31) | 0.81 | 0.26 (first 1.19) | 91.2% | 86.5% | 64.5% |
| CELL | 562 | 0.82 | 1.29 (first 1.65) | 2.44 | 0.31 | 98.8% | 85.2% | 77.8% |
| layout blocks | 232 | 0.79 (first 2.26) | 0.92 | 5.02 (first 7.27) | 0.77 (first 1.04) | 97.4% | 91.8% | 89.1% |
| SELECTION_ELEMENT | 88 | 0.30 (first 1.21) | 0.38 (first 1.27) | 0.09 (first 1.05) | 0.14 (first 1.13) | 93.2% | 86.4% | 14.8% |

WORD medians: left 0.41 pt, top 0.26 pt, width 0.28 pt, height 0.13 pt; 78.7% of WORDs within 1 pt on the left edge.
The mean left error comes from line breaks: 1.7% of WORDs are more than 10 pt off horizontally, where a line breaks
at another word than in the real output.

What is left is layout, not box rules:
- line breaks;
- a 14 pt pull quote 5.8 pt lower than real (newsletter);
- two text columns that the simulator balances differently from Word (travel itinerary in the benchmark);
- layout blocks that real Textract groups differently (a header table read as separate blocks, two columns of label
  lines read as one block).

For how the simulator compares with converting to PDF and calling Textract, see the benchmark
([`benchmarks/docx_vs_pdf_textract/RESULTS.md`](../benchmarks/docx_vs_pdf_textract/RESULTS.md)).
