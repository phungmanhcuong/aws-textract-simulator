# Round 16: held-out round of version 0.4.0

The code was frozen at commit `12a4c51` and pushed before anybody who works on it had seen one of these documents. Their
authors were separate agents with a written brief (kinds of papers, form of the truth files); they were told not to open the
simulator, its tests, its documents or the earlier rounds. Everything was scored once with that commit
(`first_measured.json`, `papers/first_measured.txt`). After that the documents were used to improve the simulator, so they say
nothing about later versions: round 17 does.

| Generator | Producer | Documents |
|---|---|---|
| `gen_unseen_reportlab.py` | ReportLab | 6: laboratory results, construction progress, school timetable, packing declaration, council minutes, utility tariff |
| `gen_unseen_pymupdf.py` | PyMuPDF | 6: vehicle inspection, maintenance log, loan amortisation, newsletter, expense claim, food safety audit |
| `gen_unseen_chrome.py` | HTML printed by Chrome | 6: patient intake, fund factsheet, licence quotation, lease summary, club report, pump specification |
| `gen_unseen_papers.py` | ReportLab | 8 invoices, receipts and identity papers (AnalyzeExpense, AnalyzeID), in `papers/` |

Real Textract was called with FORMS + TABLES + LAYOUT on every page.
