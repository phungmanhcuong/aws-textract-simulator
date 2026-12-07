"""The held-out cases Gemini wrote for the boto3 hook (2026-12-07), recorded on real Textract
(tests/fixtures/api/holdout_real.json, with tools/record_textract_holdout.py). Scored once on v0.3.0: 18 of 29.
The four that still differ are by design: .docx is read unless strict=True, and SIGNATURES and QUERIES are not
simulated (three cases follow from that)."""
import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("boto3")
HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("holdout", HERE.parent / "tools/record_textract_holdout.py")
holdout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(holdout)

KNOWN = {"detect_sync_docx_bytes", "start_analysis_all_features", "get_analysis_all_features",
         "get_analysis_token_from_other_job"}


def test_holdout_cases_agree_with_real_textract():
    cases = json.loads((HERE / "fixtures/api/holdout_cases.json").read_text())
    real = json.loads((HERE / "fixtures/api/holdout_real.json").read_text())
    got = holdout.run("sim", cases)
    names = [n for n, r in real.items() if "skipped" not in r and r.get("code") != "ProvisionedThroughputExceededException"]
    differ = {n for n in names if not holdout.same(real[n], got.get(n, {}))}
    assert differ <= KNOWN, sorted(differ - KNOWN)
