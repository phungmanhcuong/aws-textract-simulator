# Contributing

Thanks for helping. The most useful report is a document the simulator reads differently from real Amazon Textract,
with the real response attached.

## Set up

```bash
git clone https://github.com/phungmanhcuong/aws-textract-simulator && cd aws-textract-simulator
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test,pdf,tools]" ruff
```

## Check your change

```bash
ruff check .        # lint
pytest              # structure, parser compatibility, agreement with real Textract, docs checks
```

CI runs the same on Python 3.10, 3.13 and 3.14. No AWS account and no Microsoft Word are needed: the real Textract
responses and the PDFs are fixtures.

## Rules for changes

- **Real output decides.** A rule about what Textract returns goes in only with real responses that show it. Add the
  evidence (how many cases) to [docs/real-textract-findings.md](docs/real-textract-findings.md).
- **Agreement must not drop.** `tests/test_real_textract.py` and `tests/test_pdf.py` hold the measured floors. A change
  that lowers one fails; raise a floor when your change improves the number.
- **New documents are scored once before any fix.** For a benchmark round, commit the first-run scores before changing
  the code, then fix, then check that no earlier round got worse
  ([benchmark method](docs/benchmark.md#method)).
- **New tests are stories.** Each tells what a user can rely on, with mockkit's `story` fixture: a one-line docstring, then
  Given, When and Then. After a change write the document again: `pytest --mockkit-stories=docs/stories.md`.
- **No private documents.** Fixtures are generated documents with invented data. Do not add real contracts, invoices
  or personal data.

## Adding a format

See [docs/adding-a-format.md](docs/adding-a-format.md). A format is listed as supported only after it has been
compared with real Textract output.

## Docs

`docs/accuracy.md` and the chart in `docs/assets/` are generated. After a change that moves the numbers, run:

```bash
python tools/gen_docs.py --measure     # re-measure (about a minute), then rewrite the generated pages
```

`tests/test_docs.py` fails when a generated file is out of date, a link is broken, or the README example no longer
matches `examples/quickstart.py` and its output.
