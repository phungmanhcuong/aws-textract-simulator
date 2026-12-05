"""FeatureTypes FORMS: KEY_VALUE_SET blocks shaped like real ones, agreement with REAL Textract FORMS responses
(benchmarks/forms/seed: 39 pages, 426 pairs), parser compatibility and the feature switch."""
import collections
import json
import sys
from pathlib import Path

import pytest
from conftest import doc_path

from textract_simulator import analyze_document
from textract_simulator.evaluation import by_page, form_pairs, forms_agreement, key_orders, structure_errors

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import forms_report  # noqa: E402

ALL = ["FORMS", "TABLES", "LAYOUT"]
# measured on the seed set (the pages the rules were developed on); floors sit just under the measured values.
# Key recall was 89.7% until a "Selected" column's box was paired with the row's first cell instead of the cell next
# to it: that follows the documents' ground truth (rounds 13 and 14) and differs from real output on one seed document
MIN = {"key_recall": 0.87, "key_precision": 0.88, "value_given_key": 0.95, "pair_recall": 0.82}


@pytest.fixture(scope="module")
def real_orders():
    return key_orders(json.loads(p.read_text()) for p in (ROOT / "benchmarks/forms/seed").glob("*/*.json"))


def test_docx_fields_are_read():
    resp = analyze_document(doc_path("hr_form"), ALL, response="sync")
    pairs = dict(p for blocks in by_page(resp) for p in form_pairs(blocks))
    assert pairs["Employee Name:"] == "Daniel K. Chen"
    assert pairs["Full-Time (Exempt)"] == "[X]" and pairs["Part-Time"] == "[ ]"


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.parametrize("feats", [ALL, ["FORMS"], ["FORMS", "TABLES"]], ids=lambda f: "+".join(f))
def test_forms_response_is_well_formed_with_real_field_order(feats, mode, real_orders):
    pytest.importorskip("pdfplumber")
    for doc in (doc_path("hr_form"), ROOT / "benchmarks/docx_vs_pdf_textract/round8/pdf/travel_expense_claim.pdf"):
        resp = analyze_document(doc, feats, response=mode)
        orders = real_orders if mode == "sync" else None      # the real FORMS responses are synchronous ones
        assert structure_errors(resp, async_shape=(mode == "async"), field_orders=orders) == []
        kinds = collections.Counter(b["BlockType"] for b in resp["Blocks"])
        assert kinds["KEY_VALUE_SET"] and kinds["KEY_VALUE_SET"] % 2 == 0
        assert bool(kinds["TABLE"]) == ("TABLES" in feats)


def test_forms_adds_the_checkboxes_outside_tables():
    pytest.importorskip("pdfplumber")
    pdf = ROOT / "benchmarks/docx_vs_pdf_textract/round10/pdf/maintenance_request.pdf"
    count = lambda feats: sum(b["BlockType"] == "SELECTION_ELEMENT" for b in analyze_document(pdf, feats)["Blocks"])
    assert count(["TABLES", "LAYOUT"]) == 0 and count(ALL) == 3        # as the real responses: 0 and 3


def test_default_feature_types_are_unchanged():
    resp = analyze_document(doc_path("hr_form"))
    assert not any(b["BlockType"] == "KEY_VALUE_SET" for b in resp["Blocks"])


@pytest.fixture(scope="module")
def seed_totals():
    pytest.importorskip("pdfplumber")
    total = collections.Counter()
    for _, pdf, real in forms_report.documents("seed"):
        total.update(forms_agreement(analyze_document(pdf, ALL, response="sync"), real))
    return total


@pytest.mark.parametrize("metric", sorted(MIN))
def test_forms_agreement_at_least(seed_totals, metric):
    assert forms_report.rates(seed_totals)[metric] >= MIN[metric]


def test_forms_agreement_measure_itself():
    """A real response against itself agrees fully; with one value changed it does not."""
    real = json.loads((ROOT / "benchmarks/forms/seed/round8/travel_expense_claim.p1.json").read_text())
    same = forms_agreement(real, [by_page(real)[0]])
    assert same["keys_match"] == same["keys_real"] == same["values_match"] > 0
    broken = json.loads(json.dumps(real))
    blocks = {b["Id"]: b for b in broken["Blocks"]}
    value = next(b for b in broken["Blocks"] if b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["VALUE"]
                 and b.get("Relationships") and blocks[b["Relationships"][0]["Ids"][0]]["BlockType"] == "WORD")
    blocks[value["Relationships"][0]["Ids"][0]]["Text"] = "CHANGED"
    worse = forms_agreement(broken, [by_page(real)[0]])
    assert worse["values_match"] < same["values_match"] or worse["keys_match"] < same["keys_match"]


def test_parsers_read_the_fields():
    textractor = pytest.importorskip("textractor.parsers.response_parser")
    trp = pytest.importorskip("trp")
    doc = textractor.parse(analyze_document(doc_path("hr_form"), ALL))
    assert any(kv.key.text.strip() == "Employee Name:" and kv.value.text.strip() == "Daniel K. Chen"
               for kv in doc.key_values)
    assert len(doc.checkboxes) >= 10
    form = trp.Document(analyze_document(doc_path("hr_form"), ["FORMS"], response="sync")).pages[0].form
    assert form.getFieldByKey("Employee Name:").value.text == "Daniel K. Chen"


def test_realistic_confidence_follows_the_real_distribution_per_block_type():
    """confidence="realistic": the medians per block type are those of real responses (a constant is not), a KEY and
    its VALUE share one value, the result is the same on every call, and the default stays one value."""
    import statistics

    from textract_simulator.core.confidence_data import POINTS, QUANTILES
    pytest.importorskip("pdfplumber")
    pdf = ROOT / "benchmarks/docx_vs_pdf_textract/round8/pdf/travel_expense_claim.pdf"
    resp = analyze_document(pdf, ALL, confidence="realistic")
    assert resp == analyze_document(pdf, ALL, confidence="realistic")
    by_type = collections.defaultdict(list)
    for b in resp["Blocks"]:
        if "Confidence" in b:
            by_type[b["BlockType"]].append(b["Confidence"])
    med = POINTS.index(50)
    for kind in ("WORD", "LINE", "CELL"):
        assert abs(statistics.median(by_type[kind]) - QUANTILES[kind][med]) < 1.0, kind
    assert statistics.median(by_type["CELL"]) < statistics.median(by_type["WORD"]) - 3
    blocks = {b["Id"]: b for b in resp["Blocks"]}
    keys = [b for b in resp["Blocks"] if b["BlockType"] == "KEY_VALUE_SET" and b["EntityTypes"] == ["KEY"]]
    assert keys and all(blocks[b["Relationships"][0]["Ids"][0]]["Confidence"] == b["Confidence"] for b in keys)
    flat = {b["Confidence"] for b in analyze_document(pdf, ALL)["Blocks"] if "Confidence" in b}
    assert flat == {99.0}
