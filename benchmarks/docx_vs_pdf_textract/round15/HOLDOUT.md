# Round 15: held-out round

The simulator code was frozen at commit `8bf31b9` and pushed before these documents existed. The four generator
prompts were sent to Gemini (Neon, thinking level High) after that commit; the documents are scored once with that
code, and no simulator change is made on them afterwards.

| Generator | Producer | Documents | What it tests on unseen documents |
|---|---|---|---|
| `gen_holdout_e.py` | python-docx, exported by Microsoft Word | 6 `.docx` in Arial, Times New Roman and Aptos | `.docx` simulator with the newly measured fonts; form fields |
| `gen_holdout_f.py` | HTML printed by Chrome | 5 | the HTML simulator (developed on the 35 HTML documents of rounds 4-14); the PDF simulator |
| `gen_holdout_g.py` | ReportLab | 5 PDFs | the PDF fixes of this release: tables ruled with horizontal lines only over two pages, text columns with a rule between them and bulleted lists, a two-word header over right-aligned figures, form fields and checkbox options in columns |
| `gen_holdout_h.py` | PyMuPDF | 5 PDFs | the same, from another producer |

Real Textract was called with FORMS + TABLES + LAYOUT on every page.
