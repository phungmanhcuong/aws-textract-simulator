# Ground-truth check, round 3 (done before any route ran)

`python benchmarks/docx_vs_pdf_textract/freeze_truth.py round3` saved the text layer of each PDF (`<doc>.text.json`)
and checked each generator truth file (`<doc>.truth.json`) against its document: every heading, list item (with its
printed number) and table cell text printed in the PDF; merged spans matching the empty cells; for the 5 .docx
documents, table counts and sizes and checkbox states as in the .docx; for the 5 documents made straight as PDF by
reportlab, the states of AcroForm checkboxes (none of the five has one).

10 documents, 21 pages: 5 Word PDFs (11 pages) and 5 reportlab PDFs (10 pages). The check reported 6 problems:

- **5, fixed in the truth:** in `board_resolution`, the generator listed five sub-items as list items labelled
  "(a)", "(b)", "(c)". The .docx gives them level 1 of a numbering whose level 1 reads "(%2)", but Word prints them as
  plain paragraphs: no label and no list indent (Word's PDF, page 1), as with `lease_summary` in round 2. They were
  removed from `list_items` (9 -> 4); their text stays in the printed words.
- **1, kept:** "up-to-date" in `safety_audit`, which Word broke across two lines ("up-to-" / "date"), so the check's
  whole-token lookup missed it; the truth is right.

A drawn checkbox has no object in the PDF to read, so those were checked against the PDF's drawings with PyMuPDF:
`training_attendance` has 45 squares, 38 of them crossed, and `warranty_registration` 6 and 1, with the same states in
the same order as the truth.

Word export: `price_quotation` sets `w:updateFields`, so on opening it Word asked whether to update the fields (its only
fields are PAGE and NUMPAGES in the footer). The answer was Yes, and the document was then exported like the others.

No other truth file was edited.
