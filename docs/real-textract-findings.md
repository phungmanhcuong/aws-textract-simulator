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
| Per page: PAGE, all LINEs, all WORDs, SELECTION_ELEMENTs, then each TABLE with its CELLs and MERGED_CELLs, then TABLE_TITLE / TABLE_FOOTER, then LAYOUT_* in reading order | all 31 pages |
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
- line heights (single spacing, em): Calibri 1.22, Cambria 1.17, Arial and Times New Roman 1.15, Symbol 1.262,
  symbol-font checkbox glyphs 1.33;
- character widths: Calibri measured from Word's PDFs (`tools/measure_font_widths.py`) and scaled by 0.995, a factor
  fitted on the real line breaks (92.2% → 94.8% identical lines); Cambria from Times metrics x 1.09 (fitted);
  Arial = Helvetica metrics.

## Agreement now

`python tools/real_report.py` over the 10 fixture documents (31 pages): page count 10 of 10; words 98.2%; lines 96.3%;
layout classes 93.9%; table shape 77.8%; table type 83.3%; table title 83.3%; table footer 77.8%; cell text 84.2%; cell
entity types 96.6%; selection elements 100%; mean word box error 0.0031 (left) and 0.0016 (top) of the page.
