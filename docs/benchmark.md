# Benchmark

The [accuracy page](accuracy.md) says how alike the simulator's output and real Textract's output are. This page
answers a different question: **which one is right**, against ground truth that neither produced. Full tables per
round and per document are in
[`benchmarks/docx_vs_pdf_textract/RESULTS.md`](../benchmarks/docx_vs_pdf_textract/RESULTS.md).

## Method

- **Documents:** 12 rounds of generated documents (135 in total) for layout and tables, then rounds 13 to 15 for
  form fields, new formats and a second held-out round (see below). The generators were written by Google Gemini on
  request, so the documents were not designed around what the simulator handles.
- **Ground truth:** the printed words come from the text layer of the reference PDF; the structure (tables, merged
  cells, header rows, headings, lists, checkbox states) comes from the data the generator built each document from.
- **Scored once:** each round is scored before anyone looks at its documents, and that first run is committed. Fixes
  come after, and every earlier round is checked again so no document gets worse.
- **Held-out round:** for round 12 the code was frozen and pushed (commit `c9e2860`) before the 25 documents were
  generated; they were scored once and nothing was changed after.
- **"Clearly better"** means the whole bootstrap 95% interval over the round's documents favours one side.
- **PDF producers:** Microsoft Word, Apple Pages, Chrome (HTML printed to PDF), ReportLab, PyMuPDF.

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

For round 15 the code was frozen and pushed (commit `8bf31b9`) before its 21 documents were generated; they were
scored once, and no simulator change was made on them afterwards. It tests what this release added on documents
nobody had seen: form fields, HTML input, the fonts Arial, Times New Roman and Aptos, and four PDF table fixes.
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
- **PDF, where it lost:**
  - *List items* (68.4%): text set in two or three columns with a bulleted or numbered list in one of them
    (`community_notice` 40%, `staff_bulletin` 40%, `site_access_policy` 38%, `laboratory_safety_rules` 50%,
    `company_newsletter` 80%). This was an open item before the round and still is.
  - *Form fields* (88.7%): "Label: value" lines set in two columns by ReportLab (`membership_application` 50%), and
    two Word and Chrome forms (69% and 83%).
  - *Headings* (96.0%): headings above text columns in the same documents.
- **PDF, what held:** the tables ruled with horizontal lines only over two pages (`fleet_fuel_log`,
  `warehouse_receiving_log`) and the two-word headers over right-aligned figures (`sales_by_region`,
  `quarterly_headcount`) are read like real Textract reads them or better: two of the four table fixes of this
  release are confirmed on unseen documents. The fix for text columns is not: it stops the false table, but the
  lists inside the columns are still missed.


## Cost and time

| | Simulator | Real Textract |
|---|---|---|
| `.docx` | about 0.03 s per document, free, no Word, no AWS account | about 1 s of Word export, then 2.9 s and $0.015 per page |
| PDF | 0.1 to 0.3 s per page, free except pages without a text layer | about 2.5 s and $0.015 per page |

## Run it

```bash
python benchmarks/docx_vs_pdf_textract/score.py            # score every round from the files in the repository
python benchmarks/docx_vs_pdf_textract/score.py --write    # also rewrite results.json and RESULTS.md
```

No AWS call is made: the real responses are in each round's `real/` folder.
