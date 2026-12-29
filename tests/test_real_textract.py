"""Agreement with REAL Amazon Textract output (AnalyzeDocument, FeatureTypes LAYOUT + TABLES, on Word's PDF export of
each fixture document). These numbers are the project's claim; a change that lowers them fails here.

Written as stories (mockkit): Given / When / Then."""
import collections
import json

import pytest
from conftest import DOCS, FIX, doc_path, real_sync_files
from mockkit.story import feature

from textract_simulator import analyze_document, paginate
from textract_simulator.evaluation import agreement, by_page, rates

pytestmark = feature("Agreement with real Textract")

# measured on the 10 fixture documents (27 pages); thresholds sit at or just under the measured values
MIN = {"words": 0.98, "lines": 0.96, "layout": 0.94, "table_shape": 0.77, "table_type": 0.83, "table_title": 0.83,
       "table_footer": 0.77, "cell_text": 0.84, "cell_entities": 0.96, "selection": 1.0,
       # share of matched boxes whose intersection over union with the real box is at least 0.5 / 0.75
       "word_box_iou50": 0.92, "word_box_iou75": 0.85, "line_box_iou75": 0.86, "cell_box_iou75": 0.85,
       "layout_box_iou75": 0.91, "checkbox_box_iou75": 0.86}
# mean |difference| of matched WORD boxes, page fractions
MAX = {"mean_left_error": 0.0031, "mean_top_error": 0.0009, "mean_width_error": 0.0007, "mean_height_error": 0.0003}


@pytest.fixture(scope="module")
def totals():
    tot, pages_ok = collections.Counter(), 0
    for name in DOCS:
        real_pages = [by_page(json.loads(p.read_text()))[0] for p in real_sync_files(name)]
        counts, _ = agreement(analyze_document(doc_path(name), response="sync"), real_pages)
        pages_ok += counts.pop("pages_ok")
        tot.update(counts)
    return tot, pages_ok


def test_page_count_matches_real(story, request):
    """Every document has as many pages as real Textract counted."""
    story.given("the Word documents of the repository, and real Textract's answers for them")
    with story.when("they are analysed and compared"):
        agree = request.getfixturevalue("totals")[1]
    with story.then("the page counts of all of them agree"):
        assert agree == len(DOCS) > 0


@pytest.mark.parametrize("metric", sorted(MIN))
def test_agreement_at_least(story, request, metric):
    """Text, tables, layout and boxes agree with real output as measured."""
    story.given("the Word documents of the repository, and real Textract's answers for them")
    with story.when("they are analysed and compared"):
        measured = rates(request.getfixturevalue("totals")[0])
    with story.then(f"{metric} is at least {MIN[metric]:.0%}"):
        assert measured[metric] >= MIN[metric]


@pytest.mark.parametrize("metric", sorted(MAX))
def test_box_error_at_most(story, request, metric):
    """Word boxes are where real Textract sees them."""
    story.given("the Word documents of the repository, and real Textract's answers for them")
    with story.when("they are analysed and compared"):
        measured = rates(request.getfixturevalue("totals")[0])
    with story.then(f"{metric} is at most {MAX[metric]} of the page"):
        assert measured[metric] <= MAX[metric]


def test_async_shape_matches_the_real_async_job(story):
    """The pages of a job look like those of a real job."""
    story.given("the recorded pages of a real job")
    real = [json.loads(p.read_text()) for p in sorted((FIX / "real" / "async").glob("financial_report.part*.json"))]
    with story.when("the simulated response is cut into pages"):
        ours = paginate(analyze_document(doc_path("financial_report")))
    with story.then("first and last page have the same fields in the same order"):
        assert [k for k in ours[0] if k != "ResponseMetadata"] == list(real[0])     # boto3 adds ResponseMetadata
        assert [k for k in ours[-1] if k != "ResponseMetadata"] == list(real[-1])
    with story.then("pages hold 1000 blocks, and each block names its page"):
        assert len(ours[0]["Blocks"]) == len(real[0]["Blocks"]) == 1000
        assert all("Page" in b for p in ours for b in p["Blocks"])
    with story.then("the document metadata is the same"):
        assert ours[0]["DocumentMetadata"] == real[0]["DocumentMetadata"]
