# Scans: this package and real Textract against known content

The pages are PDFs whose content is known (the benchmark next door), turned into pictures the way scanners, faxes and
phones do it (`qualities.py`). Real Textract read the same files (`real/`, us-east-1, LAYOUT + TABLES, FORMS where a page
has form fields). Both answers are scored against the content, not against each other.

```mermaid
flowchart LR
    D["page with<br/>known content"] --> S["scan<br/>17 qualities"]
    S --> R["real Textract"] --> C{{"compare with<br/>the content"}}
    S --> P["this package"] --> C
```

## Unseen documents

Eight documents in 68 scans, chosen before the reader was finished. The code was committed (`894d9b8`) before they were
recorded, and they were scored once. Per cent, mean over the scans; **bold** is the better side.

| | This package, with the larger model | Built-in model only | Real Textract |
|---|---|---|---|
| Words | 98.1 | 97.9 | **98.3** |
| Words with a digit | 97.2 | 96.9 | **97.6** |
| Table cells, text and order | 90.5 | **90.6** | 89.3 |
| Tables with the right rows and columns | **82.4** | 80.9 | 71.3 |
| Tables with the right header rows | 81.6 | 79.4 | **91.2** |
| Headings | **95.7** | 94.2 | 89.6 |
| List items | 94.4 | 94.4 | **100** |
| Checkbox states (one document) | 57.8 | 57.8 | **60.0** |
| Form fields (one document) | 77.2 | 78.7 | **96.3** |

By quality, table cells (package with the larger model / real Textract):

| Better here | Worse here |
|---|---|
| clean 97.9 / 91.1, 100 dpi 96.9 / 92.2, tilted 2 degrees 97.9 / 91.1, sideways 97.4 / 91.1, faded 95.9 / 87.7, shadow 100 / 97.4, photo 98.2 / 89.3, **dirty 99.0 / 34.6** | noisy 62.8 / 94.4, blurred 77.8 / 90.1, strong JPEG 78.0 / 95.1, fax 71.8 / 88.5, worst 77.4 / 87.0, 150 dpi 92.8 / 97.4 |

"Dirty" is a page with the other side showing through, a fold, a coffee ring and punch holes: real Textract reads 84% of its
words, this package 99.8%.

- `results/unseen_first_run.txt`: every quality, both sides. The seconds were measured with eight scans side by side; one
  scan alone takes two to four.
- `results/unseen_built_in_model_only.txt`: without `textract-simulator --get-ocr-model`.
- `results/dev.txt`: the 136 scans the reader was written on. Its numbers are higher and say less.

Scored again with version 0.4.0 and the larger model on 2026-12-29: words 98.0, words with a digit 97.0, cells 90.1, right rows
and columns 80.9, header rows 81.6, headings 95.7, list items 94.4, checkbox states 57.8, form fields 74.3
(`results/unseen_version_0.4.0.txt`). That is the same as the first run for headings, lists, header rows and checkboxes, and 0.1
to 3 points lower for words, cells, table shapes and form fields. Which change since then lowered them was not looked into.

## Limits of this comparison

- The scans are made by a program from clean pages; no real paper went through a scanner.
- Four scans per quality are few: a difference of a few points for one quality can be chance.
- All pages are printed, in English, with invented content.

## Run it

```bash
pip install -e ".[ocr,test]"
python benchmarks/scans/score_scans.py unseen        # both sides; WORKERS=8 for eight side by side
python benchmarks/scans/record.py unseen             # real Textract again: billed, needs an AWS account
```
