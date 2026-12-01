# Ground-truth check, round 2 (done before either route ran)

`python benchmarks/docx_vs_pdf_textract/freeze_truth.py round2` saved the text layer of each Word PDF
(`<doc>.text.json`) and checked each generator truth file (`<doc>.truth.json`) against its document, as in round 1:
every heading, list item (with its printed number) and table cell text printed in Word's PDF; table counts and sizes
as in the .docx; merged spans matching the empty cells; checkboxes as in the .docx XML, in document order.

10 documents, 21 pages. The check reported 13 problems:

- **9, fixed in the truth:** in `lease_summary`, the generator listed nine sub-clauses as list items numbered
  "(a)", "(b)", "(c)". The .docx gives them list level 1 of a numbering whose level 1 reads "(%2)", but Word prints
  them as plain paragraphs: no label (no text, no drawing left of the line) and no list indent (Word's PDF, pages
  1-2). They were removed from `list_items` (13 -> 4); their text stays in the printed words.
- **4, kept:** hyphenated words that Word broke across two lines ("30-" / "second", "15-" / "second",
  "(water-" / "cooled", "120-" / "277V"), so the check's whole-token lookup missed them; the truth is right.

No other truth file was edited.
