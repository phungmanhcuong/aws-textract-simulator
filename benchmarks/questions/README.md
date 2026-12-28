# Questions (QUERIES)

156 questions about twelve one-page documents (invoices, orders, a lab report, forms), each with its right answers, written
before the code and before real Textract was asked. One question per document has no answer on the page.

| | This package | Real Textract |
|---|---|---|
| Six documents used while writing the code | 77 of 78 | 76 of 78 |
| Six other documents, first run | 71 of 78 | 74 of 78 |
| The same six, after fixing what the first run showed | 74 of 78 | 74 of 78 |

The middle row is what to expect on your documents: a little behind. Real Textract asks a language model; this package
searches the page for labels, table rows and columns, headings and facts in sentences ([how](../../textract_simulator/core/queries.py)),
so a question that shares no word with the page is not answered. A test that needs an exact answer sets it:
`sim.answer("Who signed?", "Ida Moreau")`.

```bash
python benchmarks/questions/score_questions.py unseen -v
```
