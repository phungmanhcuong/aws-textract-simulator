# Contributing

Thanks for helping. The most useful report is a document the simulator reads differently from real Amazon Textract,
with the real response attached.

## Set up

```bash
git clone https://github.com/phungmanhcuong/aws-textract-simulator && cd aws-textract-simulator
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test,pdf,ocr,tools]" ruff
```

## Check your change

```bash
ruff check .        # lint
pytest -n auto      # structure, parser compatibility, agreement with real Textract, docs checks (about a minute)
```

CI runs the same on Python 3.10, 3.13 and 3.14. No AWS account and no Microsoft Word are needed: the real Textract
responses and the PDFs are fixtures. Without the `ocr` extra the tests of scans are skipped.

## How the tests are written

Every test is a story of [mockkit](https://github.com/phungmanhcuong/mockkit); `tests/test_stories.py` fails when one is not.

```mermaid
flowchart LR
    T["test"] -->|Textract calls| S["Simulator<br/>what is tested"]
    S -->|"boto3: S3, SNS"| M["mockkit's HTTP server"]
    R["recorders in tools/"] -->|"boto3: S3, STS"| M
    F["tests/aws_facts.py<br/>tests/mocks/*.json"] -->|stubs| M
    M -.->|"at the end"| C(["unused stub or unknown call:<br/>the test fails"])
```

- **Given** what is there, **When** something happens, **Then** what a user can rely on. The docstring is the title.
- An expected error is read from the When: `asked = story.when("...", call)`, then `asked.raised(Kind, match="...")`.
- S3, SNS and STS are never faked by hand. Ask for the fixture `aws_by_http` and give the test a fact:
  `story.given(in_s3("an invoice in S3", "invoice.pdf", data))`. The real boto3 client then gets its answer from
  mockkit, over HTTP. mockkit's own AWS stubs are off (`mockkit_aws = false`), because they would answer the Textract
  calls instead of the simulator.
- `tests/test_together.py` uses the S3, SNS and SQS simulators of the same family, to test them together.
- After a change write the document again: `pytest -n auto --mockkit-stories=docs/stories.md`.

## Rules for changes

- **Real output decides.** A rule about what Textract returns goes in only with real responses that show it. Add the
  evidence (how many cases) to [docs/real-textract-findings.md](docs/real-textract-findings.md).
- **Agreement must not drop.** `tests/test_real_textract.py` and `tests/test_pdf.py` hold the measured floors. A change
  that lowers one fails; raise a floor when your change improves the number.
- **New documents are scored once before any fix.** For a benchmark round, commit the first-run scores before changing
  the code, then fix, then check that no earlier round got worse
  ([benchmark method](docs/benchmark.md#method)).
- **No private documents.** Fixtures are generated documents with invented data. Do not add real contracts, invoices
  or personal data.

## Adding a format

See [docs/adding-a-format.md](docs/adding-a-format.md). A format is listed as supported only after it has been
compared with real Textract output.

## Docs

`docs/accuracy.md`, `docs/comparison.md` and the chart in `docs/assets/` are generated, and so are
`benchmarks/docx_vs_pdf_textract/RESULTS.md` (`score.py --write`) and `docs/stories.md`. After a change that moves the numbers, run:

```bash
python tools/gen_docs.py --measure     # re-measure (under a minute), then rewrite the generated pages
```

`tests/test_docs.py` fails when a generated file is out of date, a link is broken, or the README example no longer
matches `examples/quickstart.py` and its output.
