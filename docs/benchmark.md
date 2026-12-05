# Benchmark

The [accuracy page](accuracy.md) says how alike the simulator's output and real Textract's output are. This page
answers a different question: **which one is right**, against ground truth that neither produced. Full tables per
round and per document are in
[`benchmarks/docx_vs_pdf_textract/RESULTS.md`](../benchmarks/docx_vs_pdf_textract/RESULTS.md).

## Method

- **Documents:** 12 rounds of generated documents (135 in total). The generators were written by Google Gemini on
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
