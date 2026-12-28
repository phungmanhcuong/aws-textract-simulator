"""Every call recorded on real Textract, asked again of the simulator (tools/recorder). A recording holds an error's
code, message and HTTP status, or an answer's fields, job status, page count and whether more pages follow.

Written as stories (mockkit): Given / When / Then."""
import json
import re
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

pytestmark = feature("Agreement with real Textract")

for needed in ("boto3", "pdfplumber", "reportlab", "pypdf", "PIL"):
    pytest.importorskip(needed)
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools.recorder import run  # noqa: E402

KNOWN = {
    # not simulated yet: pictures (no OCR in this package), QUERIES and SIGNATURES
    "core": re.compile(r"(detect|analyze|detect_s3|job)_(png|jpeg|tiff)\w*|features_signatures_only|"
                       r"queries_(ok|text_200|alias_ok|same_alias_twice|fifteen|pages_(one|star|range_star|twice))"),
}


@pytest.mark.parametrize("family", sorted(KNOWN))
def test_recorded_calls_get_the_recorded_answers(story, family):
    """A call gives the answer, or the error, that real Textract gave."""
    story.given(f"the recorded calls of the family {family!r}")
    with story.when("the simulator answers the same calls"):
        wrong = run.compare(family)
    with story.then("each answer is the recorded one, except those listed as not simulated"):
        assert {n: v for n, v in wrong.items() if not KNOWN[family].fullmatch(n)} == {}


def test_the_files_written_to_s3_are_those_of_real_textract(story):
    """OutputConfig writes the same files, with the same fields, as real Textract."""
    story.given("the files a real job wrote to its output bucket, and one of them in full")
    real = json.loads((run.RECORDED / "core.json").read_text())["_output_files"]
    one = json.loads((run.RECORDED / "core/output_file.json").read_text())
    with story.when("the simulator runs the same jobs"):
        files = run.simulate("core", in_progress=0)["_files"]      # jobs nobody polls finish too
    with story.then("the names are the same"):
        assert sorted(files) == sorted(real)
    with story.then("the access check is 16 bytes"):
        assert {len(v) for k, v in files.items() if k.endswith(".s3_access_check")} == {16}
    with story.then("a result file has the same fields in the same order, null where a block has none"):
        ours = json.loads(next(v for k, v in files.items() if k.startswith("out/analysis/") and k.endswith("/1")))
        assert list(ours) == list(one)
        assert {tuple(b) for b in ours["Blocks"]} == {tuple(b) for b in one["Blocks"]}
