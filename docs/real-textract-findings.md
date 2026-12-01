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
| Coordinates are not exactly the PDF's: on s2 the real row pitch is 15.07-15.11 pt where Word's PDF (and the simulator) has 15.12 pt, so the bottom rows are 3-4 pt off (not predictable) | s2 pages 1-2, 70 rows |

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
- line heights (single spacing, em): Calibri 1.22, Cambria 1.17, Symbol 1.262, symbol-font checkbox glyphs 1.33;
  Arial and Times New Roman 1.15 are not measured (no test document uses them);
- character widths: Calibri measured from Word's PDFs (`tools/measure_font_widths.py`) and scaled by 0.995, a factor
  fitted on the real line breaks (92.2% → 94.8% identical lines); Cambria from Times metrics x 1.09 (fitted);
  Arial = Helvetica metrics.

## Agreement now

`python tools/real_report.py` over the 10 fixture documents (27 pages): page count 10 of 10; words 98.2%; lines 96.3%;
layout classes 93.9%; table shape 77.8%; table type 83.3%; table title 83.3%; table footer 77.8%; cell text 84.2%; cell
entity types 96.6%; selection elements 100%.

Boxes of matched blocks, mean |difference| in points on the 612 x 792 page, and the share whose intersection over union
(IoU) with the real box reaches 0.5 / 0.75. "Before" is the fixed font-size band (0.75 em above to 0.20 em below the
baseline) and the 0.8 em checkbox square used until the geometry rules above:

| Block | n | Left | Top | Width | Height | IoU ≥ 0.5 | IoU ≥ 0.75 | IoU ≥ 0.75 before |
|---|---|---|---|---|---|---|---|---|
| WORD | 6,607 | 1.85 | 0.72 (before 1.25) | 0.40 | 0.18 (before 1.82) | 91.2% | 80.6% | 46.5% |
| LINE | 1,209 | 0.33 | 1.22 (before 1.31) | 0.81 | 0.26 (before 1.19) | 87.0% | 74.4% | 64.5% |
| CELL | 562 | 0.82 | 1.65 | 2.44 | 0.33 | 98.6% | 77.8% | 77.8% |
| layout blocks | 230 | 0.80 (before 2.26) | 0.99 (before 0.92) | 5.06 (before 7.27) | 0.80 (before 1.04) | 97.0% | 89.1% | 89.1% |
| SELECTION_ELEMENT | 88 | 0.30 (before 1.21) | 1.62 (before 1.27) | 0.09 (before 1.05) | 0.14 (before 1.13) | 65.9% | 31.8% | 14.8% |

WORD medians: left 0.41 pt, top 0.26 pt, width 0.28 pt, height 0.13 pt; 78.7% of WORDs within 1 pt on the left edge.
The mean left error comes from line breaks: 1.7% of WORDs are more than 10 pt off horizontally, where a line breaks
at another word than in the real output.
What is left is layout, not box rules: per-page drift of the real coordinates (the checkbox top error is s2: 1.93 pt
there, 0.43 pt on the HR form), line breaks, a 14 pt pull quote 5.8 pt lower than real (newsletter), the invoice body
1.8 pt higher than real, and layout blocks that real Textract groups differently (a header table read as separate
blocks, two columns of label lines read as one block).
