# Round 11 truth checks

- freeze_truth: 0 problems.
- gen_bench_v.py (ReportLab, dtx_b24): the page capture decoded the HTML entities in one line (the XML-escape map read `{"\"": """...}` and did not parse); restored to `&quot;` / `&#39;` before running. Nothing else changed.
