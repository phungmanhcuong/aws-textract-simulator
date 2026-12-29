# Benchmark

The [accuracy page](accuracy.md) says how alike the simulator's output and real Textract's output are. This page
answers a different question: **which one is right**, against ground truth that neither produced. Full tables per
round and per document are in
[`benchmarks/docx_vs_pdf_textract/RESULTS.md`](../benchmarks/docx_vs_pdf_textract/RESULTS.md).

## Method

- **Documents:** 17 rounds of generated documents: 208 PDFs, 61 of them also as `.docx` and 52 as HTML. Rounds 1 to 12 are
  for layout and tables, 13 and 14 for form fields, 15 to 17 are held-out rounds with everything. The generators of
  rounds 1 to 15 were written by Google Gemini on request, those of 16 and 17 by separate agents who were told not to
  open the simulator, so the documents were not designed around what it handles.
- **Ground truth:** the printed words come from the text layer of the reference PDF; the structure (tables, merged
  cells, header rows, headings, lists, checkbox states) comes from the data the generator built each document from.
- **Scored once:** each round is scored before anyone looks at its documents, and that first run is committed. Fixes
  come after, and every earlier round is checked again so no document gets worse.
- **Held-out rounds:** for rounds 12, 15, 16 and 17 the code was frozen and pushed before anybody had seen the documents;
  they were scored once. Afterwards they were used for further work, so only the first scores speak for new documents.
- **"Clearly better"** means the whole bootstrap 95% interval over the round's documents favours one side.
- **PDF producers:** Microsoft Word, Apple Pages, Chrome (HTML printed to PDF), ReportLab, PyMuPDF.

## Version 0.4.0 on all 17 rounds

Today's code, mean over the documents, against ground truth. **Not a forecast:** the rules were improved with these
documents. For documents of a new kind see the [last held-out round](#last-held-out-rounds-rounds-16-and-17).

| Measure | PDF simulator | Real Textract (208 PDFs) | `.docx` simulator | Real Textract on its PDF (61) |
|---|---|---|---|---|
| Printed words, F1 | 99.98% | 99.8% | 99.9% | 99.9% |
| Table cell texts, F1 | 96.7% | 94.5% | 99.6% | 97.0% |
| Tables found | 99.0% | 96.2% | 100% | 92.2% |
| Tables with the right rows and columns | 98.1% | 91.8% | 100% | 88.0% |
| Merged cells found | 96.3% | 97.0% | 100% | 95.7% |
| Tables with the right header rows | 98.1% | 96.1% | 99.5% | 91.7% |
| Checkbox states | 100% | 100% | 100% | 100% |
| Headings found / heading blocks that are headings | 99.5% / 98.1% | 98.1% / 98.2% | 100% / 100% | 99.3% / 99.4% |
| List items found | 99.0% | 97.4% | 100% | 97.5% |
| Form fields with the right value | 98.3% | 97.5% | 100% | 98.3% |
| Page count right | 100% | 100% | 100% | 100% |
| Word position, median distance | 0.34 pt | 0.44 pt | 4.63 pt | 0.36 pt |

Real Textract is slightly ahead on merged cells in PDFs, and far ahead on word positions of `.docx`, which are computed and not read.

## `.docx`: simulator vs converting to PDF and calling Textract

The usual way to get Textract output for a `.docx` is to convert it to PDF and send the PDF. The PDF route here is its
best case: Microsoft Word converts, then real Textract runs LAYOUT + TABLES. Simulator / PDF route, first run of each
round:

| Measure | Round 1 (10 documents) | Round 2 (10 new) | Round 3 (5 new) |
|---|---|---|---|
| Table cell texts, F1 | 99.9% / 96.6%, **simulator better** | 99.1% / 97.3% | 99.8% / 97.1% |
| Tables with the right rows and columns | 100% / 78.3%, **simulator better** | 100% / 93.3% | 100% / 83.3% |
| Printed words, F1 | 99.7% / 100.0% | 99.9% / 99.7% | 99.7% / 100.0% |
| Headings found, checkbox states, merged cells | 100% / 100% | 100% / 100% | 100% / 100% |
| Heading blocks that are headings | 100% / 100% | 99.0% / 97.5% | 88.3% / 100% |
| Tables with the right header rows | 96.7% / 85.8% | 92.5% / 100% | 86.7% / 83.3% |
| Word position, median distance to the printed word | 14.6 / 0.36 pt, **PDF route better** | 4.86 / 0.34 pt, **PDF route better** | 7.23 / 0.36 pt, **PDF route better** |

Cells without a verdict show no clear difference.

- **Simulator ahead:** table structure. Textract split or merged rows or columns in 5 of 10 documents in round 1,
  2 of 10 in round 2 and 2 of 5 in round 3; the simulator got every table's shape right.
- **PDF route ahead:** where the text sits on the page, because it reads the real render.
- **Tie:** what the text says.
- **Held-out round (10 documents, Word and Pages PDFs):** every structure measure is equal (100%); real Textract is
  clearly better on word positions (4.62 vs 0.32 pt: 1.38 pt on Word's PDFs, 7.86 pt on Pages' PDFs).

## PDF: simulator vs real Textract on the same PDF

Held-out round, 25 PDFs. PDF simulator / real Textract, against the documents' ground truth:

| Measure | 25 PDFs | Word (5) | Pages (5) | Chrome (5) | ReportLab (5) | PyMuPDF (5) |
|---|---|---|---|---|---|---|
| Table cell texts, F1 | 95.0 / 97.7% | 100 / 100% | 100 / 100% | 91.8 / 92.0% | 100 / 97.5% | 83.1 / 98.8% |
| Tables with the right rows and columns | 92 / 94% | 100 / 100% | 100 / 100% | 80 / 80% | 100 / 90% | 80 / 100% |
| Merged cells found | 100 / 94.4% | 100 / 100% | 100 / 100% | 100 / 75% | 100 / 100% | 100 / 100% |
| Header rows, checkbox states, tables found | 100 / 100% | 100 / 100% | 100 / 100% | 100 / 100% | 100 / 100% | 100 / 100% |
| Headings found / heading blocks that are headings | 99.1 / 99.6%, 96.8 / 97.5% | 100 / 100% | 100 / 100% | 95.6 / 97.8%, 100 / 100% | 100 / 100%, 84.0 / 87.5% | 100 / 100% |
| List items found | 97.8 / 100% | 95.8 / 100% | 95.8 / 100% | 100 / 100% | 100 / 100% | 100 / 100% |

- **Verdict:** no structure measure is clearly different, overall or for any producer.
- **Printed words:** the simulator is clearly better (100 vs 99.8%), but that is close to circular: the ground truth
  is the PDF's own text layer, which the simulator reads.
- **Where it lost:** a PyMuPDF table with only horizontal rules running over two pages (cells 15%), and a two-column
  newsletter (cells 61%).

> [!NOTE]
> Rounds 4 to 11 were development rounds: on their first runs real Textract was clearly better on 7 measures in round
> 4 (Chrome and PyMuPDF, then new to the rules) and on none in rounds 5 to 11. Pooled, those 80 first-run documents
> still favour real Textract on cells (91.7 vs 95.7%), checkboxes (80.4 vs 100%) and lists (84.3 vs 99.6%), mostly
> from the early rounds. The held-out round is what the final code does.

## Form fields (FORMS): rounds 13 and 14

Twenty form documents with ground-truth fields (label, value, kind: text, blank, checkbox), from Word, ReportLab,
Chrome and PyMuPDF. Real Textract was called with FORMS + TABLES + LAYOUT. First run of each round, simulator / real
Textract:

| Measure | Round 13 `.docx` (5) | Round 13 PDF (10) | Round 14 PDF (10) |
|---|---|---|---|
| Form fields found with the right value | 97.8% / 98.6% | 95.7% / 99.3% | 92.3% / 91.5% |
| Form field labels found | 97.8% / 100% | 95.7% / 100%, **real Textract better** | 93.2% / 93.7% |
| Key/value pairs that are form fields | 98.5% / 91.5%, **simulator better** | 92.1% / 87.4%, **simulator better** | 86.7% / 89.3% |

- Round 13 showed what the first rules missed (a value that wraps onto a second line, checkbox labels inside
  borderless grids, a label with an empty value cell); they were fixed before round 14.
- Round 14, on new documents from two other producers, shows no clear difference on any measure.
- Where the two differ most is which pairs they add beyond the document's fields: real Textract pairs some headings
  with the paragraph below them and table captions with their text; the simulator does not.

## Second held-out round: round 15

For round 15 the code (version 0.3.0) was frozen and pushed (commit `8bf31b9`) before its 21 documents were generated;
they were scored once. It tested what that release added on documents nobody had seen: form fields, HTML input, the fonts Arial, Times New Roman and Aptos, and four PDF table fixes.
Simulator / real Textract on the PDF, against the documents' ground truth:

| Measure | `.docx` simulator (6 Word documents) | HTML simulator (5) | PDF simulator (21 PDFs) |
|---|---|---|---|
| Table cell texts, F1 | 99.3% / 91.4%, **simulator better** | 100% / 92.3%, **simulator better** | 87.7% / 84.5% |
| Tables found | 100% / 75.0%, **simulator better** | 100% / 100% | 97.4% / 92.1% |
| Tables with the right rows and columns | 100% / 66.7%, **simulator better** | 100% / 100% | 97.4% / 89.5% |
| Tables with the right header rows | 100% / 75.0%, **simulator better** | 100% / 100% | 97.4% / 92.1% |
| Headings found | 100% / 100% | 100% / 100% | 96.0% / 100%, **real Textract better** |
| List items found | 100% / 100% | 100% / 100% | 68.4% / 100%, **real Textract better** |
| Form fields found with the right value | 98.0% / 98.0% | 95.1% / 97.2% | 88.7% / 98.2%, **real Textract better** |
| Form field labels found | 98.0% / 100% | 95.1% / 100% | 88.7% / 100%, **real Textract better** |
| Key/value pairs that are form fields | 94.0% / 78.4%, **simulator better** | 95.1% / 98.0% | 91.0% / 88.6% |
| Page count right | 100% / 100% | 100% / 100% | 100% / 100% |
| Word position, median distance | 1.48 / 0.29 pt, **real Textract better** | 42.9 / 0.43 pt, **real Textract better** | 0.33 / 0.48 pt, **simulator better** |

Cells without a verdict show no clear difference.

- **`.docx` and HTML:** every structure measure is equal or better than converting to PDF and calling Textract;
  positions are worse, for HTML by a wide margin (its layout is Word's, not a browser's).
- **Fonts:** median word distance per document: Arial 0.40 and 0.42 pt, Times New Roman 0.38 and 1.06 pt, Aptos 0.94
  and 5.71 pt (real Textract: 0.25 to 0.35 pt). Arial and Times New Roman are confirmed; Aptos is not (one document
  wraps differently from Word).
- **PDF, where it lost** (version 0.4.0 gives on the same documents: list items 94.4%, form fields 100%, headings 100%):
  - *List items* (68.4%): text set in two or three columns with a bulleted or numbered list in one of them
    (`community_notice` 40%, `staff_bulletin` 40%, `site_access_policy` 38%, `laboratory_safety_rules` 50%,
    `company_newsletter` 80%).
  - *Form fields* (88.7%): "Label: value" lines set in two columns by ReportLab (`membership_application` 50%), and
    two Word and Chrome forms (69% and 83%).
  - *Headings* (96.0%): headings above text columns in the same documents.
- **PDF, what held:** the tables ruled with horizontal lines only over two pages (`fleet_fuel_log`,
  `warehouse_receiving_log`) and the two-word headers over right-aligned figures (`sales_by_region`,
  `quarterly_headcount`) are read like real Textract reads them or better: two of the four table fixes of this
  release are confirmed on unseen documents. The fix for text columns was not: it stopped the false table, but the
  lists inside the columns were still missed.

## Last held-out rounds: rounds 16 and 17

Written by separate agents. Round 16 (18 PDFs) was scored with the code frozen at `12a4c51`, then used to improve it; round
17 (14 PDFs) with the code frozen after that, `1141b9e`. Simulator / real Textract; the last column is version 0.4.0 on
round 17, after that round had been used too:

| Measure | Round 16, first run | Round 17, first run | Round 17, version 0.4.0 |
|---|---|---|---|
| Printed words, F1 | 99.9% / 99.6%, **simulator better** | 99.7% / 99.7% | 100.0% / 99.7%, **simulator better** |
| Table cell texts, F1 | 76.0% / 86.4%, **real Textract better** | 87.3% / 90.6% | 88.6% / 90.6% |
| Tables with the right rows and columns | 63.2% / 97.2%, **real Textract better** | 83.5% / 100.0%, **real Textract better** | 96.4% / 100.0% |
| Merged cells found | 85.2% / 87.5% | 69.0% / 100.0%, **real Textract better** | 85.7% / 100.0% |
| Tables with the right header rows | 82.7% / 100.0%, **real Textract better** | 85.9% / 100.0%, **real Textract better** | 96.4% / 100.0% |
| Headings found | 94.1% / 98.6% | 93.6% / 92.6% | 98.3% / 92.6% |
| Heading blocks that are headings | 81.6% / 97.5%, **real Textract better** | 82.5% / 97.7%, **real Textract better** | 92.2% / 97.7%, **real Textract better** |
| List items found | 90.5% / 94.1% | 92.3% / 92.3% | 100.0% / 92.3% |
| Form fields with the right value | 79.2% / 97.7%, **real Textract better** | 85.9% / 99.8%, **real Textract better** | 99.4% / 99.8% |
| Key/value pairs that are form fields | 78.0% / 57.0%, **simulator better** | 73.8% / 51.1%, **simulator better** | 78.3% / 51.1%, **simulator better** |

```mermaid
flowchart LR
    F["freeze the code,<br/>push the commit"] --> D["others write<br/>new documents"] --> S["score once:<br/>this number counts"]
    S --> U["use the documents<br/>to improve the rules"] --> A["score again:<br/>development number"]
    U --> F
```

- **What to expect on a new kind of document** is the first-run column of round 17: words, headings and list items as real
  Textract, cells a little behind, table shapes and form fields clearly behind.
- Version 0.4.0 has not been scored on documents it had not seen.
- Invoices, receipts and identity papers of these rounds are in [limits](limits.md#not-simulated), scans have
  [their own benchmark](../benchmarks/scans/README.md), questions [too](../benchmarks/questions/README.md).

## Cost and time

| | Simulator | Real Textract |
|---|---|---|
| `.docx` | 0.01 s per document, free, no Word, no AWS account | about 1 s of Word export, then 2.9 s and $0.015 per page |
| HTML | 0.05 s per document | Chrome's export, then as for a PDF |
| PDF | 0.04 s per page (90% of the documents below 0.06 s) | about 2.5 s and $0.015 per page |
| Scan | 2 to 4 s per page | not timed; $0.015 per page |

The simulator's times are medians over the documents of all rounds: best of three runs in one process that had been
used before. The first call of a process also loads the packages.

## Run it

```bash
python benchmarks/docx_vs_pdf_textract/score.py            # score every round from the files in the repository
python benchmarks/docx_vs_pdf_textract/score.py --write    # also rewrite results.json and RESULTS.md
```

No AWS call is made: the real responses are in each round's `real/` folder.
