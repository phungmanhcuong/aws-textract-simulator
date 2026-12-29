"""FeatureTypes FORMS: KEY_VALUE_SET blocks shaped like real ones, agreement with REAL Textract FORMS responses
(benchmarks/forms/seed: 39 pages, 426 pairs), parser compatibility and the feature switch.

Written as stories (mockkit): Given / When / Then."""
import collections
import json
import sys
from pathlib import Path

import pytest
from conftest import doc_path
from mockkit.story import feature

from textract_simulator import analyze_document
from textract_simulator.evaluation import by_page, form_pairs, forms_agreement, key_orders, structure_errors

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import forms_report  # noqa: E402

pytestmark = feature("Forms")

ALL = ["FORMS", "TABLES", "LAYOUT"]
# measured on the seed set (the pages the rules were developed on); floors sit just under the measured values.
# Key recall was 89.7% until a "Selected" column's box was paired with the row's first cell instead of the cell next
# to it: that follows the documents' ground truth (rounds 13 and 14) and differs from real output on one seed document
MIN = {"key_recall": 0.87, "key_precision": 0.88, "value_given_key": 0.95, "pair_recall": 0.82}


@pytest.fixture(scope="module")
def real_orders():
    return key_orders(json.loads(p.read_text()) for p in (ROOT / "benchmarks/forms/seed").glob("*/*.json"))


def test_docx_fields_are_read(story):
    """Fields and checkboxes of a form are pairs of key and value."""
    story.given("the HR form")
    with story.when("it is analysed"):
        resp = analyze_document(doc_path("hr_form"), ALL, response="sync")
    pairs = dict(p for blocks in by_page(resp) for p in form_pairs(blocks))
    with story.then("the name and two checkboxes are read"):
        assert pairs["Employee Name:"] == "Daniel K. Chen"
        assert pairs["Full-Time (Exempt)"] == "[X]" and pairs["Part-Time"] == "[ ]"


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.parametrize("feats", [ALL, ["FORMS"], ["FORMS", "TABLES"]], ids=lambda f: "+".join(f))
def test_forms_response_is_well_formed_with_real_field_order(story, feats, mode, real_orders):
    """FORMS answers are built as real ones, with every mix of features."""
    story.given(f"the features {feats}, a .docx and a PDF")
    pytest.importorskip("pdfplumber")
    with story.when(f"both are analysed ({mode})"):
        answers = [analyze_document(doc, feats, response=mode) for doc in (
            doc_path("hr_form"), ROOT / "benchmarks/docx_vs_pdf_textract/round8/pdf/travel_expense_claim.pdf")]
    with story.then("each answer is well-formed and has as many keys as values"):
        assert len(answers) == 2
        for resp in answers:
            orders = real_orders if mode == "sync" else None      # the real FORMS responses are synchronous ones
            assert structure_errors(resp, async_shape=(mode == "async"), field_orders=orders) == []
            kinds = collections.Counter(b["BlockType"] for b in resp["Blocks"])
            assert kinds["KEY_VALUE_SET"] and kinds["KEY_VALUE_SET"] % 2 == 0
            assert bool(kinds["TABLE"]) == ("TABLES" in feats)


def test_forms_adds_the_checkboxes_outside_tables(story):
    """Checkboxes outside tables appear only with FORMS, as on Textract."""
    story.given("a PDF with three checkboxes outside its tables")
    pytest.importorskip("pdfplumber")
    pdf = ROOT / "benchmarks/docx_vs_pdf_textract/round10/pdf/maintenance_request.pdf"
    count = lambda feats: sum(b["BlockType"] == "SELECTION_ELEMENT" for b in analyze_document(pdf, feats)["Blocks"])
    with story.when("it is analysed without FORMS and with it"):
        without, with_forms = count(["TABLES", "LAYOUT"]), count(ALL)
    with story.then("there are 0 without FORMS and 3 with it"):
        assert (without, with_forms) == (0, 3)                             # as the real responses: 0 and 3


def test_default_feature_types_are_unchanged(story):
    """Without FORMS there are no key-value blocks."""
    story.given("the HR form")
    with story.when("it is analysed with the default features"):
        resp = analyze_document(doc_path("hr_form"))
    with story.then("no block is a KEY_VALUE_SET"):
        assert not any(b["BlockType"] == "KEY_VALUE_SET" for b in resp["Blocks"])


@pytest.fixture(scope="module")
def seed_totals():
    pytest.importorskip("pdfplumber")
    total = collections.Counter()
    for _, pdf, real in forms_report.documents("seed"):
        total.update(forms_agreement(analyze_document(pdf, ALL, response="sync"), real))
    return total


@pytest.mark.parametrize("metric", sorted(MIN))
def test_forms_agreement_at_least(story, seed_totals, metric):
    """How well the pairs agree with real Textract does not get worse."""
    story.given("the pairs of the seed documents, simulated and real")
    rates = story.when("they are compared", forms_report.rates, seed_totals)
    with story.then(f"{metric} is at least {MIN[metric]:.0%}"):
        assert rates.value[metric] >= MIN[metric]


def test_forms_agreement_measure_itself(story):
    """The measure can fail: one changed value lowers it."""
    story.given("a real response")
    real = json.loads((ROOT / "benchmarks/forms/seed/round8/travel_expense_claim.p1.json").read_text())
    with story.then("compared with itself it agrees fully"):
        same = forms_agreement(real, [by_page(real)[0]])
        assert same["keys_match"] == same["keys_real"] == same["values_match"] > 0
    with story.when("one word of a value is changed"):
        broken = json.loads(json.dumps(real))
        blocks = {b["Id"]: b for b in broken["Blocks"]}
        value = next(b for b in broken["Blocks"] if b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["VALUE"]
                     and b.get("Relationships") and blocks[b["Relationships"][0]["Ids"][0]]["BlockType"] == "WORD")
        blocks[value["Relationships"][0]["Ids"][0]]["Text"] = "CHANGED"
    with story.then("the agreement is lower"):
        worse = forms_agreement(broken, [by_page(real)[0]])
        assert worse["values_match"] < same["values_match"] or worse["keys_match"] < same["keys_match"]


def test_parsers_read_the_fields(story):
    """The libraries for Textract responses read the fields."""
    story.given("the HR form, and the libraries textractor and trp")
    textractor = pytest.importorskip("textractor.parsers.response_parser")
    trp = pytest.importorskip("trp")
    with story.when("both read the response for it"):
        doc = textractor.parse(analyze_document(doc_path("hr_form"), ALL))
        form = trp.Document(analyze_document(doc_path("hr_form"), ["FORMS"], response="sync")).pages[0].form
    with story.then("textractor finds the name and the checkboxes"):
        assert any(kv.key.text.strip() == "Employee Name:" and kv.value.text.strip() == "Daniel K. Chen"
                   for kv in doc.key_values)
        assert len(doc.checkboxes) >= 10
    with story.then("trp finds the name"):
        assert form.getFieldByKey("Employee Name:").value.text == "Daniel K. Chen"


def test_realistic_confidence_follows_the_real_distribution_per_block_type(story):
    """With confidence="realistic" the medians per block type are those of real responses, and the default stays
    one value."""
    story.given("a claim form as PDF")
    import statistics

    from textract_simulator.core.confidence_data import POINTS, QUANTILES
    pytest.importorskip("pdfplumber")
    pdf = ROOT / "benchmarks/docx_vs_pdf_textract/round8/pdf/travel_expense_claim.pdf"
    with story.when('it is analysed twice with confidence="realistic", and once without'):
        resp, again = (analyze_document(pdf, ALL, confidence="realistic") for _ in range(2))
        default = analyze_document(pdf, ALL)
    with story.then("the values are the same on every call"):
        assert resp == again
    with story.then("words, lines and cells have the medians of real ones, and cells are lower than words"):
        by_type = collections.defaultdict(list)
        for b in resp["Blocks"]:
            if "Confidence" in b:
                by_type[b["BlockType"]].append(b["Confidence"])
        med = POINTS.index(50)
        for kind in ("WORD", "LINE", "CELL"):
            assert abs(statistics.median(by_type[kind]) - QUANTILES[kind][med]) < 1.0, kind
        assert statistics.median(by_type["CELL"]) < statistics.median(by_type["WORD"]) - 3
    with story.then("a key and its value share one number"):
        blocks = {b["Id"]: b for b in resp["Blocks"]}
        keys = [b for b in resp["Blocks"] if b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["KEY"]]
        assert keys and all(blocks[b["Relationships"][0]["Ids"][0]]["Confidence"] == b["Confidence"] for b in keys)
    with story.then("the default is 99 everywhere"):
        flat = {b["Confidence"] for b in default["Blocks"] if "Confidence" in b}
        assert flat == {99.0}
