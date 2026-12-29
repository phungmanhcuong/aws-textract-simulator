# Limits

What the simulator does not do, or does only approximately. Each item was measured or is stated as untested.

## The boto3 hook

| Topic | Here |
|---|---|
| Operations | all 38 of boto3. An operation a newer boto3 adds raises `NotSimulated` until it is written |
| Adapters | made, listed, tagged, versioned, deleted as on Textract. Nothing is trained: a version with a readable manifest becomes `ACTIVE` with made-up evaluation figures, and does not change answers (use `sim.answer`) |
| Insights | projects, blueprints, jobs and their files in S3, compared with 12 recorded result files. Values are looked up by rules, where AWS asks a language model: 62 of 63 recorded values are the same (the other one Textract cut off), but all on four papers. Summaries begin with `[simulated]` unless a test sets them; figures get no caption; bold text and links are not marked; documents in a packet are split by their page numbers |
| Sensitive data in Insights | found by form: addresses, email, phone, bank, card and social security numbers, names with a label. Names in running text are missed |
| Formats | `.docx`, HTML, PDF, PNG, JPEG and TIFF; pictures and scanned pages need the `[ocr]` extra or `ocr_images`; `strict=True` refuses `.docx` and HTML, as Textract refuses `.docx` |
| Jobs | finish after `in_progress` polls, or at once with `in_progress=0` (use that when your code waits for a message and never polls); a JobId ends after 7 days of `sim.clock` |
| Messages | kept in `sim.notifications`; with `sns=` a boto3 SNS client they are published to the topic. The `RoleArn` is not checked |
| `OutputConfig`, `KMSKeyId` | result files are written with the S3 client, named and formed as real ones; a key is checked only with `kms=` a boto3 KMS client |
| Size limits | 10 MB, one page and 9,000 points for synchronous calls, 500 MB and 3,000 pages for jobs. The message for more than 3,000 pages and the error for more than 500 MB were not recorded |
| Throttling | none unless a test asks (`fail_next`, `job_limit`). A failure reaches your code at once; `retries=True` sends it through the client's own retries first |
| `HumanLoopConfig` | always answered as an unknown flow definition |
| PDF without `pdfplumber` installed | `ImportError` that names the extra to install |
| A file that does not parse | `UnsupportedDocumentException`; a job starts and ends `FAILED` with `INVALID_DOCUMENT_TYPE` (PDF), `INVALID_IMAGE_TYPE` (anything else) or `PASSWORD_PROTECTED_DOCUMENT`, all as recorded |

## PDF: documents of a new kind

The rules were written with the benchmark's documents. How much to expect on a document they have not met is measured
by held-out rounds; the last one ([round 17](../benchmarks/docx_vs_pdf_textract/round17/HOLDOUT.md), 14 documents):

| | simulator | real Textract |
|---|---|---|
| words | 99.7% | 99.7% |
| table cells | 87.3% | 90.6% |
| tables with the right rows and columns | 83.5% | 100% |
| form fields with the right value | 85.9% | 99.8% |
| headings found | 93.6% | 92.6% |
| list items found | 92.3% | 92.3% |

The code was improved with these documents afterwards. Version 0.4.0 gives on the same 14: cells 88.6%, right rows and
columns 96.4%, form fields 99.4%, headings 98.3%, list items 100%. It has not been scored on new documents, so the
table above is the last evidence of how it does on them.

## Not simulated

| Feature | Status |
|---|---|
| `QUERIES` | answered by searching the page, not by a language model: a question that shares no word with the page gets no answer ([how well](../benchmarks/questions/README.md)); `sim.answer(question, text)` sets an answer |
| `SIGNATURES` | drawn and scanned signatures; pasted pictures need the `[ocr]` extra. Written on 11 drawn pages, not on real handwriting |
| `FORMS`: a heading paired with the paragraph below it, and pairs no rule predicts | not simulated (12.9% of the 426 pairs real Textract returns on the forms seed set, `tools/forms_report.py`); see [accuracy](accuracy.md) |
| AnalyzeExpense | fields and line items by rules, where Textract uses a trained model. Expect it to be weaker on a layout it has not met: on three sets of new papers, each scored before the simulator was changed for it, 60%, 70% and 72% of the fields were right (real Textract 95%, 91%, 94%) and 53%, 43% and 82% of the line item cells (100%, 98%, 98%). On the same 32 papers it now gives 98% and 99%. English papers only. `sim.field(name, text)` sets a field |
| AnalyzeID | US driver's licences, identity cards and passports, as on Textract; compared on ten plain specimens, not on photographs of real cards |
| AnalyzeLending | 35 kinds of page are told apart by their titles; eight were compared with real answers. W-2, payslip, bank statement and utility bill give Textract's field lists, the others their own labels as `OTHER` |
| `.doc`, and other formats | not supported; see [adding a format](adding-a-format.md) |
| Handwriting (`TextType: HANDWRITING`) | every WORD is `PRINTED` |

## `Confidence`

By default one value for all blocks (99.0). Real Textract varies it per block: WORD and LINE about 100, CELL about
93, checkboxes about 74, layout blocks 82 to 99. `confidence="realistic"` draws each block's value from the
distribution of its block type in real responses (of 186 documents in this repository; fitted on one half of them,
the medians of the other half are within 2 points for WORD, LINE, CELL, tables and most layout blocks, and 13 points
apart for checkboxes). The distribution is right per block type; which block gets a low value is not predicted, so a
simulated low value does not point at a block Textract would doubt.

## `.docx`

- Positions and page breaks are computed, not rendered. Character widths and WORD box heights are measured for
  Calibri and Cambria (the fonts of the test documents) and, on one specimen page each, for Arial, Times New Roman
  and Aptos: against real Textract output of Word's PDF, 94.7%, 94.4% and 87.1% of their WORD boxes reach an IoU of
  0.75. On six unseen documents (held-out round 15) the median word distance was 0.40 and 0.42 pt for
  Arial, 0.38 and 1.06 pt for Times New Roman, 0.94 and 5.71 pt for Aptos: Aptos is not confirmed. Any other font
  uses scaled Helvetica or Times metrics: not measured, and it can wrap differently.
- The layout follows Microsoft Word. A PDF made from the same file by Apple Pages is laid out differently (median
  word distance 7.86 pt on the held-out round, against 1.38 pt for Word's PDFs).
- Checkbox boxes are measured for ☐/☒ printed in Segoe UI Symbol and MS Gothic; Wingdings symbols and legacy form
  checkboxes use the Segoe UI Symbol values.
- Not handled: text wrapping around floating objects, floating tables, right-to-left and vertical text.

## HTML

The HTML simulator turns the page into a Word document in memory and lays that out like `.docx`. On the 52 HTML
documents of the benchmark, against ground truth:

| Measure | HTML simulator | Real Textract on Chrome's PDF |
|---|---|---|
| Printed words, F1 | 99.3% | 99.8% |
| Table cell texts, F1 | 96.5% | 92.8% |
| Tables with the right rows and columns | 100% | 92.5% |
| Header rows, merged cells, checkbox states | 100% | 98.0%, 92.9%, 100% |
| Headings found / heading blocks that are headings | 100% / 93.3% | 97.3% / 97.6% |
| List items found | 100% | 99.4% |
| Form fields with the right value (18 documents) | 87.3% | 97.3% |
| Page count right | 88.5% (46 of 52) | 100% |

- **Form fields in columns:** labels and values set in columns of a CSS grid are often not found: 58% of the fields of round
  17 (real Textract 100%), against 97% to 100% in the rounds before.
- **Positions are approximate.** The layout is Word's, not a browser's: the median word is 50 pt from where Chrome prints
  it, and 6 of 52 documents break onto a different number of pages. Boxes are not comparable with real output; text,
  tables, lists and headings are.
- These documents were used to develop the simulator. On 5 HTML documents it had not seen then (held-out round 15):
  cell texts, tables, headings and lists 100%, page count right 5 of 5, form fields 95.1%, median word distance
  42.9 pt.
- Read: the document's own `<style>` rules (tag, class and id selectors, descendants), inline styles, `@page` size,
  margins and page-number boxes, flex rows and grids of blocks (set as columns), table spans, `<thead>` header rows.
- Not read: external style sheets, scripts, images, floats, absolute positioning, `column-count`, pseudo-elements and
  most pseudo-classes, `<select>`, `<textarea>` and text `<input>` values.
- A short bold paragraph is read as a section heading, as in `.docx`; in HTML such a paragraph is often a label.

## PDF

Tested on PDFs from Word for Mac and Apple Pages (Quartz), Chrome (Skia), ReportLab and PyMuPDF.

- Pages set in two or three text columns were the weak point of held-out round 15 (list items 68.4%, form fields 88.7%;
  real Textract 100% and 98.2%). Version 0.4.0 finds 94.4% and 100% on the same documents; two of its eight documents
  with lists still lose items (`site_access_policy` 75%, `company_newsletter` 80%).
- A Word table drawn with horizontal rules only and shaded header cells can be split into several tables (round 13
  `expense_reimbursement`, still so).
- Merged cells are found less surely than by real Textract on layouts of a new kind: 69% against 100% on the unseen documents
  of round 17, 85.7% after they were used.
- Characters that a PDF gives no Unicode mapping for come out as `(cid:N)` (ReportLab's bullet is mapped).
- An OCR'd PDF is read as its invisible text layer.
- Rotated and vertical text are not handled.
- Borderless tables, headings and page headers are inferred from the layout and can differ from Textract's model.

## Scans and photos

Read with the `[ocr]` extra, in two to four seconds per page. On 68 unseen scans ([benchmark](../benchmarks/scans/README.md)):

- As good as or better than real Textract: words, table cells, tables, headings; far better on pages with print showing
  through from the back, folds and stains.
- Behind real Textract: form fields, lists, header rows, and small print on very bad scans.
- Handwriting is not read reliably. Latin script is what was measured.
- The engine's built-in model is used alone unless the larger one has been fetched (`textract-simulator --get-ocr-model`).
- A picture does not say how large the page is; its shorter side is taken as 8.5 inches.

## Decisions of Textract's model

Some of what real Textract returns cannot be predicted from the file, and the simulator does not try: a lone line on
a page called LAYOUT_HEADER, one Word table returned as two TABLEs, OCR slips ("IoT" read as "loT"). The cases seen
are listed in [real Textract findings](real-textract-findings.md).
