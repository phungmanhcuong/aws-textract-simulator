# Limits

What the simulator does not do, or does only approximately. Each item was measured or is stated as untested.

## Not simulated

| Feature | Status |
|---|---|
| `QUERIES`, `SIGNATURES` feature types | not simulated; `analyze_document` raises `ValueError` for them |
| `FORMS`: a heading paired with the paragraph below it, and pairs no rule predicts | not simulated (about 10% of the pairs real Textract returns); see [accuracy](accuracy.md) |
| AnalyzeExpense, AnalyzeID, lending APIs | not simulated |
| Images (PNG, JPEG, TIFF) | refused: Textract reads them natively |
| `.doc`, and other formats | not supported; see [adding a format](adding-a-format.md) |
| Handwriting (`TextType: HANDWRITING`) | every WORD is `PRINTED` |

## `Confidence`

By default one value for all blocks (99.0). Real Textract varies it per block: WORD and LINE about 100, CELL about
93, checkboxes about 74, layout blocks 82 to 99. `confidence="realistic"` draws each block's value from the
distribution of its block type in the real responses of this repository (186 documents; fitted on one half of them,
the medians of the other half are within 2 points for WORD, LINE, CELL, tables and most layout blocks, and 13 points
apart for checkboxes). The distribution is right per block type; which block gets a low value is not predicted, so a
simulated low value does not point at a block Textract would doubt.

## `.docx`

- Positions and page breaks are computed, not rendered. Character widths and WORD box heights are measured against
  real output for Calibri and Cambria, the fonts of the test documents. Other fonts (Arial, Times New Roman, Aptos
  and the rest) use scaled metrics: not measured, and they can wrap differently.
- The layout follows Microsoft Word. A PDF made from the same file by Apple Pages is laid out differently (median
  word distance 7.86 pt on the held-out round, against 1.38 pt for Word's PDFs).
- Checkbox boxes are measured for ☐/☒ printed in Segoe UI Symbol and MS Gothic; Wingdings symbols and legacy form
  checkboxes use the Segoe UI Symbol values.
- Not handled: text wrapping around floating objects, floating tables, right-to-left and vertical text.

## PDF

Tested on PDFs from Word for Mac and Apple Pages (Quartz), Chrome (Skia), ReportLab and PyMuPDF.

- Multi-column pages under a full-width title are read as tables, or with lines running across the columns (open).
- A table with only horizontal rules that runs over two pages can lose its columns (one document of the held-out
  round).
- Characters that a PDF gives no Unicode mapping for come out as `(cid:N)` (ReportLab's bullet is mapped).
- An OCR'd PDF is read as its invisible text layer.
- Rotated and vertical text are not handled.
- Borderless tables, headings and page headers are inferred from the layout and can differ from Textract's model.

## Decisions of Textract's model

Some of what real Textract returns cannot be predicted from the file, and the simulator does not try: a lone line on
a page called LAYOUT_HEADER, one Word table returned as two TABLEs, OCR slips ("IoT" read as "loT"). The cases seen
are listed in [real Textract findings](real-textract-findings.md).
