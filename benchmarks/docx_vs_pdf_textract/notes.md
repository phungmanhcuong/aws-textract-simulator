## What the rounds found

### Round 1 (first run with code 21a5b63)

- **Simulator clearly better on table structure.** Table cell texts 99.9% vs 96.6%, tables with the right rows and
  columns 100% vs 78.3%: real Textract split or merged rows or columns of a table in 5 of the 10 documents.
- **PDF route clearly better on positions** (median 0.36 pt vs 14.6 pt), and the simulator got 2 page counts wrong.
- **Causes, each checked against Word with probe documents of its own and fixed after the run:**
  1. Column widths. These python-docx files keep a default table grid; Word sizes the columns from the cells' own
     widths. A probe put the columns at +75/+225 pt, not the grid's +150/+300 pt. The narrow grid doubled the
     length of two tables in the simulator, which caused both wrong page counts and most of the 14.6 pt.
  2. A header taller than the top margin pushes the body down, and a tall footer pulls the page bottom up (probe:
     48, 45 and 37 lines a page, as in Word).
  3. Checkbox lines are as tall as the largest ascent plus descent of their fonts, glyph font included.
  4. A line must end within the page body (no tolerance).
- With these fixes the round-1 documents score 100% on printed words and page counts, with positions at 1.09 pt.
  They are no longer unseen, so round 2 is the test of the fixed simulator.

### Round 2 (first run with code 0e12a0e, ten new documents)

- **No content measure is clearly different with 10 documents.**
  - The simulator is ahead on table cell texts (99.1% vs 97.3%), table shapes (100% vs 93.3%), list items
    (100% vs 92.9%) and heading precision.
  - It is behind on header rows (92.5% vs 100%) and on words on the right page (99.4% vs 99.7%).
- **Positions:** the PDF route is again clearly better.
- **The simulator's misses come from two causes, neither fixed (a fix needs a new round to confirm it):**
  - `lease_summary`: the file numbers nine sub-clauses "(a)", "(b)", "(c)" with a valid-looking list level, but Word
    prints them as plain paragraphs, with no label and no indent; why was not found. The simulator follows the file:
    - it prints 9 labels Word did not;
    - it indents the clauses;
    - it pushes the signature table to the next page. Word starts that table at the foot of page 2 and repeats its
      header row on page 3, so the simulator also misses one copy of that row's words (printed words 98.9% on this
      document) and is 41 pt off on positions.
  - Signature tables (cells with "____" lines): the simulator marks the first row as a column header, where the truth
    and real Textract mark none (2 of 2 tables).
- **Real Textract's misses:**
  - 2 tables with the wrong rows or columns (`course_transcript`, `employee_timesheet`);
  - 2 of 4 list items in `lease_summary`;
  - OCR slips in `product_catalog` (98.0% printed words) and `meeting_agenda`.

### Round 3 (first run with code 7fdf692, ten new documents: 5 .docx exported by Word, 5 PDFs made by ReportLab)

The .docx simulator against the PDF route, on the 5 Word documents:

- **No content measure is clearly different with 5 documents.**
  - Ahead: table cell texts (99.8% vs 97.1%), tables found and table shapes (100% vs 83.3%), list items (100% vs
    87.5%).
  - Behind: heading precision (88.3% vs 100%) and printed words (99.7% vs 100%).
- **Positions:** the PDF route is clearly better again (7.23 vs 0.36 pt).
- **The misses repeat the open causes of round 2:**
  - Signature tables: the simulator marks the first row as a column header and returns the party names as
    SECTION_HEADER blocks; the truth and real Textract have neither (`rental_application`, `vehicle_inspection`; in
    `vehicle_inspection` real Textract returned no table there at all).
  - `board_resolution` numbers five sub-items "(a)", "(b)", "(c)" as `lease_summary` did. Word again prints them as
    plain paragraphs; the simulator prints the labels and indents the items (79.2 pt from the page edge, where Word's
    items start at 61.2 pt), so its lines and its page break move (5.8 pt median position error).
  - `safety_audit`: the page breaks differ from Word's (95.8% of the words on the right page, 28.7 pt median); the
    cause was not investigated.

The PDF simulator against the PDF route, on all 10 PDFs (both read the same PDF):

- **No measure is clearly different with 10 documents.**
- **On the 5 Word PDFs** it matched or beat real Textract on every structure measure:
  - tables found and table shapes: 100% vs 83.3%;
  - header rows: 100% vs 83.3%;
  - list items: 100% vs 87.5%;
  - cell texts: 100% vs 97.1%.
- **On the 5 ReportLab PDFs** (a producer the rules had not seen) it lost:
  - checkbox states: 0% vs 100%;
  - list items: 50% vs 100%;
  - table shapes: 70% vs 90%;
  - heading precision: 86.7% vs 100%.
- **Five causes, fixed after the run.** These documents are no longer unseen, so the fixes are not confirmed:
  - ReportLab fills its checkbox squares white. The reader took only unfilled squares for checkboxes and turned the
    others into ruling lines, which also split the attendance table into 121 rows by 7 columns.
  - ReportLab writes "•" in Helvetica as code 127, which pdfminer cannot map ("(cid:127)"), so no bullet was seen.
  - Right-aligned amounts in a borderless table do not share a left edge, so the table broke up and its bold rows
    became headings.
  - A title wrapped onto two lines (16 pt) was not taken for a title (the rule allowed one line).
  - "Session Date and Venue:" in bold before a plain date was taken for a heading (most of its characters are bold).
- **Left as is:** in `utility_bill` the company name above the title is LAYOUT_HEADER in real output and TITLE here.
  One document is not enough for a rule.
- **Real Textract's misses:**
  - a table missed or given the wrong rows or columns in `price_quotation` and `vehicle_inspection`;
  - `quarterly_budget`'s borderless variance table (the simulator's too, at first);
  - 2 of 4 list items in `board_resolution`.
- **Time:** the PDF simulator read the 10 PDFs in 1.3 s; real Textract took 52 s for the 21 pages (about $0.32).

### Reading

- **What a document says.** Both routes print the words almost perfectly (99.7-100%) and get headings, checkboxes and
  merged cells right on these documents.
- **Table structure.** This is where the simulator leads: in every round real Textract got the rows or columns of
  some tables wrong (5 of 10 documents, then 2 of 10, then 2 of 5), while the simulator got every table's shape
  right. The lead is clear in round 1 and not clear in rounds 2 and 3.
- **PDF.** Reading the PDF's text layer gives the exact words. On Word's PDFs the structure rules did as well as
  Textract or better on unseen documents. On a producer the rules had not seen (ReportLab), five reader and layout
  rules were missing; a new round, ideally with another producer, would show whether more are.
- **Where the text is printed.** The PDF route is better here: it reads the real render, while the simulator
  estimates the layout.
- **Cost.** The simulator is free, takes about 0.03 s per document, and needs no Word and no AWS account. The PDF route
  takes about 1 s of Word export per document plus about 2.9 s and $0.015 per page.

### Not tested

- Text inside pictures: the generators were told to leave it out, because the ground truth cannot cover it. Real
  Textract reads such text; the simulator reads it only with an OCR callback.
- Converters other than Microsoft Word, such as LibreOffice.
- FORMS, QUERIES and SIGNATURES feature types.

### Correction

An earlier report of this project blamed most of the checkbox position error in `s2_long_table` on real Textract
drifting against the PDF. Most of that error was the simulator's own row height for MS Gothic checkboxes, which was
0.37 pt too tall a row (fixed after round 1).
