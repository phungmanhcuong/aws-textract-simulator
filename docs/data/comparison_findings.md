## What was learned from the comparison

The comparison was run first with the simulator as it was (commit `6941aef`), to find documents where another parser
did better. There were 23 such cases in 135 PDFs. Each was checked against the page before anything was changed.

| Document | What another parser got right | Cause in the simulator | Result of the fix |
|---|---|---|---|
| round 9 `school_newsletter` | pdfplumber, PyMuPDF, Docling, OpenDataLoader: no table on a three-column page | text columns with bulleted lists were read as a borderless table | cell texts 48.6% → 100%, list items 0% → 83.3% |
| round 12 `quarterly_newsletter` | Camelot, Docling: the 7 x 3 table | a page-length rule between two text columns joined heading rules and the table into one grid | table shape 0% → 100%, cell texts 61.2% → 100% |
| round 12 `stock_take_variance` | PyMuPDF, Docling: a 36-row table ruled with horizontal lines only, over two pages | rows 31 pt apart ended the table after its second row | cell texts 15.4% → 100%, table shape 0% → 100% |
| round 6 `warehouse_report` | PyMuPDF, Docling: five columns | the first word of the header "Reorder point", over right-aligned figures, became a column of its own | table shape 50% → 100% |

Over all 135 PDFs the four fixes made 12 per-document measures better and none worse. Round 12 was the held-out round
of the earlier benchmark; two of the fixes come from its documents, so the simulator's round 12 column above is no
longer a result on unseen documents. Two of the four were confirmed on the unseen documents of
[round 15](benchmark.md#second-held-out-round-round-15).

Checked and **not** changed:

- **`.docx` cell texts** (Docling and mammoth 100%, simulator 99.5% on the development documents): in the 7 documents
  behind the difference, the simulator returns "water-" "cooled" for a word that Word breaks at its hyphen, and the
  words of a merged cell in the order of the cells under them. Real Textract returns the same in 6 of the 7
  documents, so this is how Textract reads the page, and the simulator keeps it.
- **A strip of four label/value pairs read as a 2 x 4 table** (round 9 `job_posting`; the ruling-line parsers return
  no table there): real Textract returns the same 2 x 4 table.
- **Learned table models** (Docling, Marker, Unstructured hi-res): they need model downloads and take 2 to 7 seconds
  per document against 0.1 to 0.2; on these born-digital documents none is clearly better than the rules on any
  measure.

Still open, where another parser is better: a Word table drawn with horizontal rules and shaded header cells that is
split (round 13 `expense_reimbursement`; a detector built for it made two other documents worse and was not kept).
Solved since: a numbered list set in two columns under a full-width title (round 10 `house_rules_notice`) and numbered
section headings read as list items (round 11 `safety_data_sheet_excerpt`); both now find every list item and heading.
