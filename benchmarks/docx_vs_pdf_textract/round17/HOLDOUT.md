# Round 17: held-out round after the work on round 16

The 14 documents and 12 invoices, receipts and identity papers were written by separate agents with a written brief; they were
told not to open the simulator, its tests and documents, or the earlier rounds. The simulator was frozen at commit `1141b9e`
(for `papers/` also) and scored once: `first_measured.json`, `papers/first_measured.txt`. No simulator change was made
after looking at one of these documents and before that score.

`measured_before_round16.json` is the version before round 16 (`12a4c51`) on the same documents: what the work on
round 16 brought on documents it was not made for.

| | before round 16 | frozen for round 17 | real Textract |
|---|---|---|---|
| tables with the right rows and columns | 68.4% | 83.5% | 100% |
| table cells, F1 | 80.4% | 87.3% | 90.6% |
| right header rows | 75.9% | 85.9% | 100% |
| form fields with the right value | 82.6% | 85.9% | 99.8% |
| headings found | 97.4% | 93.6% | 92.6% |

Afterwards the documents were used to improve the simulator.
