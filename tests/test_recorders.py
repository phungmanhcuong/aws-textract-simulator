"""The two recorders in tools/ that call real Textract, run here without AWS: the simulator answers Textract, and mockkit
S3 and STS, which accept only the calls listed in mocks/recorders (boto3 checks the parameters against the service model).

Written as stories (mockkit): Given / When / Then."""
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest
from aws_facts import in_s3, not_in_s3
from mockkit.story import feature

boto3 = pytest.importorskip("boto3")
from textract_simulator import Simulator  # noqa: E402

pytestmark = feature("The recorders of real Textract")

ROOT = Path(__file__).resolve().parent.parent
REGION = "ap-southeast-1"
TWO = (ROOT / "tests/fixtures/docx/documents/meeting_minutes.docx").read_bytes()


ONE_BUCKET = "recorders/a_bucket_made_used_and_deleted"
STEPS = ("account", "make the bucket", "put the PDF", "list the bucket", "delete the PDF", "delete the bucket")


@pytest.fixture()
def pdf():
    """Asked for before `aws`, so that a skip leaves no stub unused."""
    pytest.importorskip("pdfplumber")


@pytest.fixture()
def aws(aws_by_http, monkeypatch):
    """A started simulator, which reads the recorder's object from S3: a two-page .docx, and no missing.pdf."""
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    for fact in (in_s3("the object", "mixed.pdf", TWO, path="/{bucket}/mixed.pdf", lenient=True),
                 not_in_s3("no other object", "missing.pdf", path="/{bucket}/missing.pdf", lenient=True)):
        aws_by_http.load_doc(fact.stub, fact.text)
    with Simulator():
        yield aws_by_http


def cleaned_up(aws) -> bool:
    """The six calls of mocks/recorders were made once each, in this order."""
    aws.in_order(*(aws.verify(stub=name, times=1) for name in STEPS))
    return True


def test_create_bucket_has_no_expected_bucket_owner(story):
    """Why the recorders pass no ExpectedBucketOwner to create_bucket: S3 has no such parameter there."""
    story.given("the S3 operations the recorders use")
    s3 = boto3.client("s3", region_name=REGION, aws_access_key_id="t", aws_secret_access_key="t")
    with story.when("their parameters are looked up in boto3"):
        members = {op: s3.meta.service_model.operation_model(op).input_shape.members
                   for op in ("CreateBucket", "PutObject", "ListObjectsV2", "DeleteObject", "DeleteBucket")}
    with story.then("CreateBucket is the only one without the parameter"):
        assert [op for op, names in members.items() if "ExpectedBucketOwner" not in names] == ["CreateBucket"]


def test_holdout_recorder_on_real_names_the_bucket_owner(story, aws):
    """The recorder of the held-out calls works, and leaves nothing in AWS."""
    story.given("S3 takes one bucket with one file, made and deleted by the account STS names", stub=ONE_BUCKET)
    spec = importlib.util.spec_from_file_location("holdout_real", ROOT / "tools/record_textract_holdout.py")
    holdout = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(holdout)
    location = {"S3Object": {"Bucket": "${bucket}", "Name": "${pdf_key}"}}
    with story.when("it records four calls"):
        out = holdout.run("real", [
            {"name": "sync", "op": "detect_document_text", "params": {"Document": {"Bytes": "${docx}"}}},
            {"name": "start", "op": "start_document_text_detection", "params": {"DocumentLocation": location}},
            {"name": "get", "op": "get_document_text_detection", "params": {"JobId": "${job:start}"}, "wait": True},
            {"name": "other", "op": "list_adapters"},
        ])
    with story.then("the allowed ones are recorded and the other is skipped"):
        assert out["sync"]["ok"] and out["start"]["keys"] == ["JobId"]
        assert out["get"]["JobStatus"] == "SUCCEEDED" and out["other"] == {"skipped": "op 'list_adapters' not allowed"}
    with story.then("the bucket was emptied and deleted"):
        assert cleaned_up(aws)


def test_holdout_recorder_empties_the_bucket_when_a_case_stops_the_run(story, aws):
    """A run that breaks still cleans up."""
    story.given("S3 takes one bucket with one file, made and deleted by the account STS names", stub=ONE_BUCKET)
    spec = importlib.util.spec_from_file_location("holdout_stop", ROOT / "tools/record_textract_holdout.py")
    holdout = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(holdout)
    run = story.when("a case has no name", holdout.run, "real", [{"op": "detect_document_text"}])
    with story.then("the run stops"):
        assert run.raised(KeyError)
    with story.then("the bucket was emptied and deleted all the same"):
        assert cleaned_up(aws)


def test_api_recorder_names_the_bucket_owner_and_writes_the_cases(story, pdf, aws, monkeypatch, tmp_path):
    """The recorder of the API writes the file the tests compare with."""
    story.given("S3 takes one bucket with one file, made and deleted by the account STS names", stub=ONE_BUCKET)
    story.given("the recorder in a folder of its own")
    script = ROOT / "tools/record_textract_api.py"
    (tmp_path / "tests/fixtures/api").mkdir(parents=True)      # the script writes beside the folder it is in
    monkeypatch.setattr(sys, "argv", [script.name, str(ROOT)])
    with story.when("it is run"):
        code = compile(script.read_text(), str(script), "exec")
        # another file name: coverage measures the script itself and not a file of its name in tmp_path
        exec(code, {"__name__": "__main__", "__file__": str(tmp_path / "tools" / "recorder.py")})
    with story.then("the bucket was emptied and deleted"):
        assert cleaned_up(aws)
    with story.then("the file has the recorded cases, with the recorded errors"):
        out = json.loads((tmp_path / "tests/fixtures/api/real_textract_api.json").read_text())
        real = json.loads((ROOT / "tests/fixtures/api/real_textract_api.json").read_text())
        assert set(out) == set(real) and out["same_token_same_job"] is True
        assert out["get_done"]["JobStatus"] == "SUCCEEDED" and out["get_page_maxresults_2"]["next"]
        for name in ("get_bad_job_id", "start_bytes_not_allowed", "analyze_bad_feature", "get_bad_next_token"):
            assert (out[name]["code"], out[name]["message"]) == (real[name]["code"], real[name]["message"])
