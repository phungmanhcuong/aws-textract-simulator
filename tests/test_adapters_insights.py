"""Adapters, tags and Textract Insights (blueprints, projects, jobs and their files in S3), compared with what real
Textract wrote for the same calls (tests/fixtures/api/recorded).

Written as stories (mockkit): Given / When / Then."""
import importlib
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

for needed in ("boto3", "pdfplumber", "reportlab", "pypdf", "PIL"):
    pytest.importorskip(needed)
import boto3  # noqa: E402
from botocore import xform_name  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402
from botocore.validate import ParamValidator  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from textract_simulator import Simulator  # noqa: E402
from textract_simulator.core import blueprint, pii  # noqa: E402
from tools.recorder import run  # noqa: E402
from tools.recorder.documents import document  # noqa: E402

pytestmark = feature("Adapters and Insights")
REAL = run.RECORDED / "insights/files"


def client():
    return boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")


@pytest.fixture()
def textract():
    s3 = run.MemoryS3("bucket", set())
    with Simulator(s3=s3) as sim:
        t = client()
        t.simulator, t.s3 = sim, s3
        yield t


@pytest.fixture(scope="module")
def insights():
    """The recorded Insights calls asked of the simulator: (answers, {job: {file: bytes}})."""
    got = run.simulate("insights")
    folders: dict = {}
    for name, answer in got.items():
        uri = (answer.get("full") or {}).get("OutputConfiguration", {}).get("S3Uri") if name.endswith("_result") else None
        if uri:
            ident = uri.split("/")[-2]
            folders[name[:-7]] = {k.split(ident + "/", 1)[1]: v for k, v in got["_files"].items() if ident in k}
    return got, folders


def shape(real, ours, at="") -> list:
    """Where two JSON values have other keys or types (a list is compared by its first item)."""
    number = (int, float)
    if type(real) is not type(ours) and not (isinstance(real, number) and isinstance(ours, number)):
        return [f"{at}: {type(real).__name__} / {type(ours).__name__}"]
    if isinstance(real, dict):
        if set(real) != set(ours):
            return [f"{at}: {sorted(set(real) ^ set(ours))}"]
        return [x for k in real for x in shape(real[k], ours[k], f"{at}.{k}")]
    return shape(real[0], ours[0], at + "[]") if isinstance(real, list) and real and ours else []


def test_every_operation_of_boto3_is_simulated(story):
    """No operation of the installed boto3 is missing, and each answer has the form boto3 defines."""
    story.given("the operations of the installed boto3")
    model = client().meta.service_model
    with story.when("each is looked for in the simulator"):
        missing = [n for n in model.operation_names if not hasattr(Simulator, f"_op_{n}")]
    with story.then("each one is there"):
        assert missing == [] and model.operation_names
    asked: dict = {}
    with story.when("the recorded calls of all families are asked"):
        for family in ("core", "documents", "papers", "adapters", "insights"):
            answers = run.simulate(family)
            for c in importlib.import_module(f"tools.recorder.cases_{family}").CASES:
                if answers[c["name"]]["ok"]:
                    asked.setdefault(c["op"], []).append(answers[c["name"]].get("full") or {})
    names = {xform_name(n): n for n in model.operation_names}
    with story.then("every operation is asked at least once, and its answer fits boto3's definition"):
        seen = {names.get(op, op) for op in asked}
        assert set(model.operation_names) - seen == set()
        for op, answers in asked.items():
            for answer in answers:
                body = {k: v for k, v in answer.items() if k != "ResponseMetadata"}
                report = ParamValidator().validate(body, model.operation_model(names.get(op, op)).output_shape)
                assert not report.has_errors(), (op, report.generate_report())


def test_an_adapter_lives_from_creation_to_use(story, textract):
    """An adapter version becomes ACTIVE and can then be used in AnalyzeDocument."""
    story.given("an adapter, and a manifest in S3")
    textract.s3.files["manifest.jsonl"] = b'{"source-ref": "s3://bucket/a.pdf"}\n'
    ident = textract.create_adapter(AdapterName="orders", FeatureTypes=["QUERIES"])["AdapterId"]
    with story.when("a version is made and looked at until it is ready"):
        version = textract.create_adapter_version(AdapterId=ident, DatasetConfig={"ManifestS3Object": {"Bucket": "bucket", "Name": "manifest.jsonl"}},
                                                  OutputConfig={"S3Bucket": "bucket"})["AdapterVersion"]
        states = [textract.get_adapter_version(AdapterId=ident, AdapterVersion=version)["Status"] for _ in range(3)]
    with story.then("it goes from in progress to active"):
        assert (states[0], states[-1]) == ("CREATION_IN_PROGRESS", "ACTIVE")
    ask = lambda v: textract.analyze_document(Document={"Bytes": document("invoice")}, FeatureTypes=["QUERIES"],
                                              QueriesConfig={"Queries": [{"Text": "What is the invoice number?"}]},
                                              AdaptersConfig={"Adapters": [{"AdapterId": ident, "Version": v}]})
    read = story.when("a document is read with it", ask, version)
    with story.then("the answer is the one without it"):
        assert [b["Text"] for b in read.value["Blocks"] if b["BlockType"] == "QUERY_RESULT"] == ["INV-2025-0318"]
    read = story.when("a version is named that does not exist", ask, "9")
    with story.then("it is refused"):
        assert read.raised(ClientError)


@pytest.mark.parametrize("job", sorted(p.name for p in REAL.iterdir() if p.is_dir()))
def test_insights_files_have_the_form_of_the_real_ones(story, request, job):
    """Every file a job writes has the name, fields and types of the file real Textract wrote."""
    story.given(f"the files real Textract wrote for {job!r}")
    with story.when("the simulator runs the same job"):
        ours = request.getfixturevalue("insights")[1][job]
    names = [str(p.relative_to(REAL / job)) for p in (REAL / job).rglob("*") if p.is_file()]
    plain = lambda n: "table.csv" if n.endswith(".csv") else n
    with story.then("the simulator wrote each of them"):
        assert {plain(n) for n in names} <= {plain(n) for n in ours}
    with story.then("each JSON file has the same fields and types"):
        for n in (n for n in names if n.endswith(".json")):
            different = shape(json.loads((REAL / job / n).read_text()), json.loads(ours[n]))
            assert [d for d in different if "LINE_ITEMS_MATCH_SUBTOTAL" not in d] == [], n


def test_insights_values_are_the_real_ones(story, insights):
    """The fields of a blueprint get the values real Textract gave them."""
    story.given("eight results real Textract wrote for blueprints, with 63 fields")
    total, other = 0, {}
    with story.when("the simulator's values are compared with them"):
        for job, n in (("job_full", 0), ("job_split", 0), ("job_split", 1), ("job_public", 0), ("job_no_match", 0),
                       ("job_licence_oregon", 0), ("job_passport", 0), ("job_receipt_diner", 0)):
            f = f"0/custom/{n}/result.json"
            real, ours = (json.loads(x)["inference_result"] for x in ((REAL / job / f).read_text(), insights[1][job][f]))
            total += len(real)
            other.update({k: (v, ours[k]) for k, v in real.items() if ours[k] != v})
    with story.then("all 63 are the same, line items included, but one that real Textract cut off"):
        assert (total, other) == (63, {"authority": ("United States Department of S", "United States Department of State")})


def test_sensitive_data_is_found_and_masked(story, request):
    """The redacted copy holds no address, email, phone or bank number."""
    story.given("a document with addresses, emails, phone and bank numbers, and real Textract's redacted copy")
    page = lambda text: json.loads(text)["pages"][0]["representation"]["markdown"]
    f = "0/extraction/0/redacted/result.json"
    with story.when("the simulator writes its redacted copy"):
        ours = page(request.getfixturevalue("insights")[1]["job_full"][f])
    with story.then("as many of each kind are masked as in the real file"):
        real = page((REAL / "job_full" / f).read_text())
        for kind in ("ADDRESS", "EMAIL", "PHONE", "US_BANK_ROUTING_NUMBER", "US_BANK_ACCOUNT_NUMBER", "SWIFT_CODE"):
            assert ours.count(f"[{kind}]") == real.count(f"[{kind}]") > 0, kind
    with story.then("nothing of them is left"):
        assert not any(x in ours for x in ("@meridiancloud", "555-0192", "121000358", "4820195734", "Harbor Boulevard"))


def test_kinds_of_sensitive_data(story):
    """Numbers are told apart by their form, a card number by its check digit."""
    text = "SSN 078-05-1120, card 4111 1111 1111 1111, not a card 4111 1111 1111 1112, Employee name: Dana Whitfield, Attn: Accounts Payable"
    story.given("a text with a social security number, a card number, one with a wrong check digit, a person and a department")
    with story.when("sensitive data is looked for"):
        found = [(kind, text[a:b]) for a, b, kind in pii.find(text, ["ALL"])]
    with story.then("each is found once, and a department is not a person"):
        assert found == [("US_SOCIAL_SECURITY_NUMBER", "078-05-1120"), ("CREDIT_DEBIT_CARD_NUMBER", "4111 1111 1111 1111"), ("NAME", "Dana Whitfield")]


def test_a_test_sets_summary_and_field(story, textract):
    """A summary is marked as simulated unless the test gives it; a blueprint's field can be given too."""
    story.given("a project with a summary and an invoice blueprint")
    schema = json.dumps({"class": "Invoice", "properties": {"InvoiceNumber": {"type": "string"}, "Risk": {"type": "string", "inferenceType": "inferred"}}})
    bp = textract.create_blueprint(BlueprintName="b", Schema=schema)["BlueprintArn"]
    project = textract.create_project(ProjectName="p", ExtractionConfiguration={
        "Granularity": {"Types": ["PAGE"]}, "BoundingBox": {"State": "DISABLED"},
        "OutputFormat": {"TextFormat": {"Types": ["MARKDOWN"]}, "AdditionalFileFormat": {"State": "DISABLED"}}},
        GenerativeConfiguration={"Summarization": {"State": "ENABLED"}}, CustomConfiguration={"Blueprints": [{"BlueprintArn": bp}]})["ProjectArn"]
    textract.s3.files["in.pdf"] = document("invoice")

    def read() -> tuple:
        job = textract.start_document_insights(ProjectArn=project, InputConfiguration={"S3Uri": "s3://bucket/in.pdf"},
                                               OutputConfiguration={"S3Uri": "s3://bucket/out/"})["JobArn"]
        while (got := textract.get_document_insights(JobArn=job))["Status"] == "IN_PROGRESS":
            pass
        folder = got["OutputConfiguration"]["S3Uri"][len("s3://bucket/"):].rsplit("/", 1)[0]
        load = lambda n: json.loads(textract.s3.files[f"{folder}/0/{n}/0/result.json"])
        return load("extraction")["document"]["summary"], load("custom")["inference_result"]
    with story.when("nothing is set"):
        summary, values = read()
    with story.then("the summary says that it is simulated, and what is not on the page is empty"):
        assert summary.startswith("[simulated]") and values == {"InvoiceNumber": "INV-2025-0318", "Risk": ""}
    with story.when("the test sets both"):
        textract.simulator.answer("summary", "An invoice.")
        textract.simulator.field("Risk", "low")
    with story.then("the files hold what was set"):
        assert read() == ("An invoice.", {"InvoiceNumber": "INV-2025-0318", "Risk": "low"})


def test_a_field_takes_one_of_its_fixed_values(story):
    """A field with "enum" is answered with one of its values, or left empty."""
    read = blueprint.Extract({"class": "Note", "fields": {}, "types": {}}, [], 0, 99.0, {})
    kind = {"enum": ["Single", "Married filing jointly", "M"]}
    story.given("a field that is Single, Married filing jointly or M")
    with story.when("it is read from four texts"):
        got = [read._typed(kind, t) for t in ("single", "status: married filing jointly", "m", "home")]
    with story.then("the value is found in the text, in its own spelling; a single letter must stand alone"):
        assert got == ["Single", "Married filing jointly", "M", ""]


def test_the_public_blueprints_are_there(story, textract):
    """The 35 blueprints AWS offers can be listed and read."""
    story.given("a new simulator")
    with story.when("the blueprints of the service are listed"):
        some = textract.list_blueprints(ResourceOwner="SERVICE", MaxResults=100)["Blueprints"]
    with story.then("there are 35, and each has a schema that keeps the rules"):
        assert len(some) == 35
        assert all(blueprint.problem(textract.get_blueprint(BlueprintArn=b["BlueprintArn"])["Schema"]) == "" for b in some)
