"""QUERIES and SIGNATURES: answers to questions, and handwritten signatures.

Written as stories (mockkit): Given / When / Then."""
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

for needed in ("boto3", "pdfplumber", "reportlab", "cv2"):
    pytest.importorskip(needed)
import boto3  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "benchmarks/questions")]
import score_questions as questions_score  # noqa: E402

from textract_simulator import Simulator, analyze_document, view  # noqa: E402
from tools.recorder.documents import document  # noqa: E402
from tools.recorder.signed import SIGNED  # noqa: E402

pytestmark = feature("Questions and signatures")
RECORDED = REPO / "tests/fixtures/api/recorded/signatures"


def client():
    return boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")


@pytest.mark.parametrize("which, least", [("dev", 76), ("unseen", 73)])
def test_questions_are_answered(story, which, least):
    """Questions about invoices, orders, reports and forms get the right answer."""
    story.given("78 questions about six documents, with their right answers")
    with story.when("they are asked"):
        got = questions_score.score(which)
    with story.then(f"at least {least} answers are right (real Textract: {got['real']})"):
        assert got["asked"] == 78 and got["sim"] >= least


def test_the_blocks_of_an_answer(story):
    """An answer has the blocks, fields and places of a real one."""
    real = json.loads((RECORDED / "queries_all_features.json").read_text())["Blocks"]
    story.given("the real answer to two questions, with all features asked for")
    with Simulator():
        with story.when("the simulator gets the same call"):
            ours = client().analyze_document(
                Document={"Bytes": document("one")}, FeatureTypes=["TABLES", "FORMS", "LAYOUT", "QUERIES", "SIGNATURES"],
                QueriesConfig={"Queries": [{"Text": "What is the order number?", "Alias": "ORDER", "Pages": ["*"]},
                                           {"Text": "Who is the customer?"}]})["Blocks"]
    pick = lambda blocks: [b for b in blocks if b["BlockType"].startswith("QUERY")]
    with story.then("the questions, the answers and their fields are the same"):
        assert [(b["BlockType"], b.get("Text"), b.get("Query"), sorted(b)) for b in pick(ours)] == \
            [(b["BlockType"], b.get("Text"), b.get("Query"), sorted(b)) for b in pick(real)]
    with story.then("an answer lies where the real one lies"):
        for a, b in zip(pick(ours), pick(real)):
            if "Geometry" in a:
                x, y = a["Geometry"]["BoundingBox"], b["Geometry"]["BoundingBox"]
                assert all(abs(x[k] - y[k]) < 0.006 for k in x)
    with story.then("they stand before the layout, on the page and in its list of children"):
        kinds = [b["BlockType"] for b in ours]
        assert max(i for i, k in enumerate(kinds) if k.startswith("QUERY")) < kinds.index("LAYOUT_TITLE" if "LAYOUT_TITLE" in kinds else next(
            k for k in kinds if k.startswith("LAYOUT")))
        assert {b["Id"] for b in pick(ours)} <= set(ours[0]["Relationships"][0]["Ids"])


def test_a_test_sets_the_answer(story):
    """sim.answer() gives the answer a test needs, or none."""
    with Simulator() as sim:
        t = client()
        ask = lambda q: view(t.analyze_document(Document={"Bytes": document("one")}, FeatureTypes=["QUERIES"], QueriesConfig={
            "Queries": [{"Text": q, "Alias": "A"}]})).answers["A"]
        story.given("an order, and the simulator")
        with story.when("an answer is set for one question, and none for another"):
            sim.answer("What is the mood?", "cheerful")
            sim.answer("What is the order number?", None)
        with story.then("it is given, however the question is written"):
            assert ask("what is  the MOOD?") == "cheerful"
        with story.then("None means that there is no answer"):
            assert ask("What is the order number?") == ""
        with story.then("other questions are looked up on the page"):
            assert ask("Who is the customer?") == "Harbor Lane Bakery"
        with story.when("the simulator is reset"):
            sim.reset()
        with story.then("the given answers are forgotten"):
            assert ask("What is the order number?") == "48213"


@pytest.mark.parametrize("name", sorted(SIGNED))
def test_signatures_are_found_where_real_textract_finds_them(story, name):
    """Drawn, pasted, scanned and photographed signatures are found; charts, logos and empty lines are not."""
    real = view(json.loads((RECORDED / f"signed_{name}.json").read_text())).signatures
    data, _ = SIGNED[name]()
    story.given(f"the page {name!r}, on which real Textract found {len(real)} signature(s)")
    with story.when("it is analysed"):
        ours = view(analyze_document(data, ["SIGNATURES"], response="sync")).signatures
    with story.then("the same number is found, at the same places"):
        order = lambda boxes: sorted(boxes, key=lambda b: b["Left"])
        assert len(ours) == len(real)
        for a, b in zip(order(ours), order(real)):
            assert all(abs(a[k] - b[k]) < 0.01 for k in a)
