"""The held-out cases Gemini wrote for the boto3 hook (2026-12-07), recorded on real Textract
(tests/fixtures/api/holdout_real.json, with tools/record_textract_holdout.py). Scored once on v0.3.0: 18 of 29.
The one that still differs is by design: a .docx is read unless strict=True.

Written as stories (mockkit): Given / When / Then."""
import importlib.util
import json
from pathlib import Path

import pytest
from mockkit.story import feature

pytestmark = feature("Agreement with real Textract")

pytest.importorskip("boto3")
HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("holdout", HERE.parent / "tools/record_textract_holdout.py")
holdout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(holdout)

KNOWN = {"detect_sync_docx_bytes"}


def test_holdout_cases_agree_with_real_textract(story):
    """Calls written to break the simulator are answered as real Textract answered them."""
    story.given("the held-out calls and the recorded answers")
    cases = json.loads((HERE / "fixtures/api/holdout_cases.json").read_text())
    real = json.loads((HERE / "fixtures/api/holdout_real.json").read_text())
    with story.when("the simulator answers the same calls"):
        got = holdout.run("sim", cases)
        names = [n for n, r in real.items() if "skipped" not in r and r.get("code") != "ProvisionedThroughputExceededException"]
        differ = {n for n in names if not holdout.same(real[n], got.get(n, {}))}
    with story.then("28 of 29 are the same; the other is a .docx, which the simulator reads"):
        assert len(names) == 29 and differ == KNOWN
