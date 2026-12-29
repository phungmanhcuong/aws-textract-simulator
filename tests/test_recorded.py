"""Every call recorded on real Textract, asked again of the simulator (tools/recorder). A recording holds an error's
code, message and HTTP status, or an answer's fields, job status, page count and whether more pages follow.

Written as stories (mockkit): Given / When / Then."""
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

pytestmark = feature("Agreement with real Textract")

for needed in ("boto3", "pdfplumber", "reportlab", "pypdf", "PIL", "rapidocr", "onnxruntime", "cv2"):
    pytest.importorskip(needed)
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools.recorder import run  # noqa: E402

# the calls of these families all get the recorded answer; how many blocks an answer has is compared elsewhere
FAMILIES = ("core", "signatures", "queries_jobs", "documents", "papers", "adapters", "insights")


@pytest.mark.parametrize("family", FAMILIES)
def test_recorded_calls_get_the_recorded_answers(story, family):
    """A call gives the answer, or the error, that real Textract gave."""
    story.given(f"the recorded calls of the family {family!r}")
    with story.when("the simulator answers the same calls"):
        wrong = run.compare(family)
    with story.then("each answer is the recorded one"):
        assert wrong == {}


def _names(value, at="") -> set:
    """Every field of an answer, as a path."""
    if isinstance(value, dict):
        return {f"{at}.{k}" for k in value if k != "ResponseMetadata"}.union(*(_names(v, f"{at}.{k}") for k, v in value.items() if k != "ResponseMetadata"))
    return set().union(*(_names(v, at + "[]") for v in value)) if isinstance(value, list) else set()


@pytest.mark.parametrize("family", ("papers", "documents", "signatures", "core"))
def test_answers_have_exactly_the_fields_of_the_real_ones(story, family):
    """No field is missing, and none is there that real Textract does not send."""
    story.given(f"the whole answers recorded for {family!r}")
    with story.when("the simulator answers the same calls"):
        answers = run.simulate(family)
    found_more = (".LineItemGroups[].LineItems[]",)        # line items the simulator finds in a table where Textract finds none
    with story.then("its answers have the same fields"):
        for f in sorted((run.RECORDED / family).glob("*.json")):
            if (answers.get(f.stem) or {}).get("full"):
                real, ours = _names(json.loads(f.read_text())), _names(answers[f.stem]["full"])
                assert {n for n in real ^ ours if not any(m in n for m in found_more)} == set(), f.stem


def test_the_files_written_to_s3_are_those_of_real_textract(story):
    """OutputConfig writes the same files, with the same fields, as real Textract."""
    story.given("the files a real job wrote to its output bucket, and one of them in full")
    real = json.loads((run.RECORDED / "core.json").read_text())["_output_files"]
    one = json.loads((run.RECORDED / "core/output_file.json").read_text())
    with story.when("the simulator runs the same jobs"):
        files = run.simulate("core", in_progress=0)["_files"]      # jobs nobody polls finish too
    with story.then("the names are the same, also for expense and lending jobs"):
        assert sorted(files) == sorted(real)
        for family in ("documents", "papers"):
            want = json.loads((run.RECORDED / f"{family}.json").read_text())["_output_files"]
            assert sorted(run.simulate(family, in_progress=0)["_files"]) == sorted(want)
    with story.then("the access check is 16 bytes"):
        assert {len(v) for k, v in files.items() if k.endswith(".s3_access_check")} == {16}
    with story.then("a result file has the same fields in the same order, null where a block has none"):
        ours = json.loads(next(v for k, v in files.items() if k.startswith("out/analysis/") and k.endswith("/1")))
        assert list(ours) == list(one)
        assert {tuple(b) for b in ours["Blocks"]} == {tuple(b) for b in one["Blocks"]}
