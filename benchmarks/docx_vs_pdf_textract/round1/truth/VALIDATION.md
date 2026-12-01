# Ground-truth check (done before either route ran)

`python benchmarks/docx_vs_pdf_textract/freeze_truth.py` saved the text layer of each Word PDF (`<doc>.text.json`)
and checked each generator truth file (`<doc>.truth.json`) against its document:

- every heading, list item (with its printed number) and table cell text is printed in Word's PDF;
- the number of tables and each table's rows x columns match the .docx (python-docx);
- each merged span covers exactly the cells the truth leaves empty (null);
- the checkboxes (checked, in a table, glyph or content control) match the .docx XML in document order.

Result: 10 documents, 16 pages, **0 problems**; no truth file was edited.

The check itself was tested on copies of `insurance_claim` with planted mistakes, each flagged: a flipped checkbox,
a changed cell text, a dropped table row, a heading that is not in the document (4 of 4).
