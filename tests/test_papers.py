"""Invoices, receipts, identity papers and loan papers: AnalyzeExpense, AnalyzeID and AnalyzeLending, compared field by
field with what real Textract read on the same papers (invented ones: tools/recorder/papers.py).

Written as stories (mockkit): Given / When / Then."""
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

for needed in ("boto3", "pdfplumber", "reportlab", "pypdf"):
    pytest.importorskip(needed)
import boto3  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import tools.recorder.cases_papers as cases  # noqa: E402, F401  (adds the papers to the documents)
from textract_simulator import Simulator  # noqa: E402
from tools.recorder import run  # noqa: E402
from tools.recorder.documents import document  # noqa: E402

pytestmark = feature("Invoices, identity papers and loan papers")
RECORDED = run.RECORDED / "papers"
INVOICES = sorted(p.stem for p in RECORDED.glob("*.json") if "ExpenseDocuments" in p.read_text()[:4000] and p.stem != "package_result")
IDS = sorted(p.stem for p in RECORDED.glob("*.json") if p.stem.startswith(("licence", "passport")))


@pytest.fixture()
def textract():
    with Simulator() as sim:
        client = boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")
        client.simulator = sim
        yield client


def real(name: str) -> dict:
    return json.loads((RECORDED / f"{name}.json").read_text())


def key(text: str) -> str:
    return "".join(text.lower().split()).strip(".,;:")


def summary(answer: dict) -> list:
    return [(f["Type"]["Text"], key(f["ValueDetection"]["Text"])) for e in answer["ExpenseDocuments"] for f in e["SummaryFields"]
            if f["Type"]["Text"] != "OTHER"]


def items(answer: dict) -> list:
    return [[(f["Type"]["Text"], key(f["ValueDetection"]["Text"])) for f in i["LineItemExpenseFields"] if f["Type"]["Text"] in (
        "PRICE", "QUANTITY", "UNIT_PRICE", "PRODUCT_CODE")] for e in answer["ExpenseDocuments"] for g in e["LineItemGroups"] for i in g["LineItems"]]


def test_there_are_invoices_and_ids(story):
    """The recordings the tests below run on are there."""
    story.given("the recordings of real Textract")
    with story.when("they are counted by kind"):
        count = len(INVOICES), len(IDS)
    with story.then("there are nine invoices and receipts, and four identity papers"):
        assert count == (9, 4)


@pytest.mark.parametrize("name", INVOICES)
def test_an_invoice_is_read_as_real_textract_reads_it(story, textract, name):
    """Vendor, receiver, addresses, dates, numbers, totals and line items agree with real AnalyzeExpense."""
    want = real(name)
    story.given(f"the paper {name!r} and real Textract's answer")
    with story.when("it is analysed"):
        got = textract.analyze_expense(Document={"Bytes": document(f"paper_{name}")})
    with story.then("at least 7 in 10 summary fields are the same, value by value"):
        a, b = summary(want), summary(got)
        assert sum(f in b for f in a) >= 0.7 * len(a)
    with story.then("nearly all of what is given is right"):
        assert sum(f in a for f in b) >= 0.8 * len(b)
    with story.then("quantities, prices and codes of every line item are the same"):
        assert [sorted(i) for i in items(got)] == [sorted(i) for i in items(want)]
    with story.then("total and tax carry the currency real Textract gives them"):
        money = lambda r: {(f["Type"]["Text"], f["Currency"]["Code"]) for e in r["ExpenseDocuments"] for f in e["SummaryFields"]
                           if f.get("Currency") and f["Type"]["Text"] in ("TOTAL", "TAX", "SUBTOTAL")}
        assert money(got) == money(want)


@pytest.mark.parametrize("name", IDS)
def test_an_identity_paper_is_read_as_real_textract_reads_it(story, textract, name):
    """All 21 fields of a licence or passport agree, with normalised dates and the empty entries."""
    story.given(f"the specimen {name!r} and real Textract's answer")
    fields = lambda r: [(f["Type"]["Text"], f["ValueDetection"]["Text"].replace(".", ""), f["ValueDetection"].get("NormalizedValue"))
                        for f in r["IdentityDocuments"][0]["IdentityDocumentFields"]]
    with story.when("it is analysed"):
        got = textract.analyze_id(DocumentPages=[{"Bytes": document(f"paper_{name}")}])
    with story.then("every field is the same, in the same order"):
        assert fields(got) == fields(real(name))


def test_a_loan_package_is_sorted_and_read(story):
    """A package of eight papers is split into its kinds, and each kind gives its fields."""
    story.given("a PDF with a W-2, a 1099-INT, a payslip, a bank statement, a utility bill, an invoice, a receipt and a licence")
    with story.when("a lending job has read it"):
        got = run.simulate("papers")
    kind = lambda r: r["PageClassification"]["PageType"][0]["Value"]
    ours, want = got["package_result"]["full"]["Results"], real("package_result")["Results"]
    with story.then("every page is of the kind real Textract found"):
        assert [kind(r) for r in ours] == [kind(r) for r in want]
    with story.then("the summary is the same"):
        a, b = got["package_summary"]["full"]["Summary"], real("package_summary")["Summary"]
        assert a["DocumentGroups"] == b["DocumentGroups"] and set(a["UndetectedDocumentTypes"]) == set(b["UndetectedDocumentTypes"])
    with story.then("payslip, bank statement and utility bill agree field by field, the W-2 in all but two"):
        for page, missed in ((0, 2), (2, 0), (3, 0), (4, 0)):
            read = lambda r: [(f["Type"], key(" ".join(v["Text"] for v in f["ValueDetections"])))
                              for f in r["Extractions"][0]["LendingDocument"]["LendingFields"]]
            a, b = read(ours[page]), read(want[page])
            assert [n for n, _ in a] == [n for n, _ in b] and sum(x != y for x, y in zip(a, b)) <= missed


def test_a_test_sets_a_field(story, textract):
    """sim.field() gives a field the value a test needs."""
    story.given("a receipt")
    data = {"Bytes": document("paper_receipt_cafe")}
    with story.when("the test sets the total, and a field the paper does not have"):
        textract.simulator.field("TOTAL", "$1,000,000.00")
        textract.simulator.field("PO_NUMBER", "PO-1")
    got = {f["Type"]["Text"]: f["ValueDetection"]["Text"] for f in textract.analyze_expense(Document=data)["ExpenseDocuments"][0]["SummaryFields"]}
    with story.then("both are in the answer, the rest is as printed"):
        assert (got["TOTAL"], got["PO_NUMBER"], got["VENDOR_NAME"]) == ("$1,000,000.00", "PO-1", "Harbor Lane Bakery")


UNSEEN = [REPO / "benchmarks/docx_vs_pdf_textract" / p for p in ("round16/papers", "round16/papers2", "round17/papers")]


@pytest.mark.parametrize("folder", UNSEEN, ids=lambda p: f"{p.parent.name}-{p.name}")
def test_papers_written_by_others_are_read_right(story, folder):
    """32 invoices, receipts and identity papers by separate authors, against what is printed on them. (Each set was first scored
    before the simulator had seen it: first_measured.txt.)"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(f"score_{folder.parent.name}_{folder.name}", folder / "score_papers.py")
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    story.given(f"the {len(rules.NAMES)} papers of {folder.parent.name}/{folder.name} and their true content")
    total = dict.fromkeys(("fields", "right", "cells", "cells_right"), 0)
    with story.when("they are analysed"):
        with Simulator():
            client = boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")
            for name in rules.NAMES:
                s = rules.score(rules.ask(client, name), json.loads((folder / "truth" / f"{name}.json").read_text()))
                total = {k: v + s[k] for k, v in total.items()}
    with story.then("at least 94% of the fields and 97% of the line item cells are right"):
        assert total["right"] >= 0.94 * total["fields"] and total["cells_right"] >= 0.97 * total["cells"], total
