"""The two recorders in tools/ that call real Textract, run here without AWS: the simulator answers Textract, and S3 and
STS are boto3 clients with canned answers that accept only the calls listed (parameter names are checked against the
service model).

Written as stories (mockkit): Given / When / Then."""
import importlib.util
import io
import json
import sys
import time
from pathlib import Path

import pytest
from mockkit.story import feature

boto3 = pytest.importorskip("boto3")
from botocore.stub import ANY, Stubber  # noqa: E402

from textract_simulator import Simulator  # noqa: E402

pytestmark = feature("The recorders of real Textract")

ROOT = Path(__file__).resolve().parent.parent
REGION = "ap-southeast-1"
ACCOUNT = "123456789012"
TWO = (ROOT / "tests/fixtures/docx/documents/meeting_minutes.docx").read_bytes()


class FakeS3:
    """What the simulator reads S3Object documents from: one object, a two-page .docx."""
    def get_object(self, Bucket, Key, **kw):
        if Key != "mixed.pdf":
            raise KeyError(Key)
        return {"Body": io.BytesIO(TWO)}


@pytest.fixture()
def pdf():
    """Asked for before `aws`, so that a skip leaves no canned answer unused."""
    pytest.importorskip("pdfplumber")


@pytest.fixture()
def aws(monkeypatch):
    """A started simulator and the S3 calls a recorder made. boto3.client("s3") and ("sts") give stubbed clients: a
    bucket is made, one object put, listed and deleted, the bucket deleted, each call after the first only with
    ExpectedBucketOwner = the account STS named."""
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    make = boto3.client
    s3, sts = make("s3", region_name=REGION), make("sts", region_name=REGION)
    owned = {"Bucket": ANY, "ExpectedBucketOwner": ACCOUNT}
    with Stubber(s3) as s3_calls, Stubber(sts) as sts_calls, Simulator(s3=FakeS3()):
        sts_calls.add_response("get_caller_identity", {"Account": ACCOUNT})
        s3_calls.add_response("create_bucket", {},
                              {"Bucket": ANY, "CreateBucketConfiguration": {"LocationConstraint": REGION}})
        s3_calls.add_response("put_object", {}, {**owned, "Key": "mixed.pdf", "Body": ANY})
        s3_calls.add_response("list_objects_v2", {"Contents": [{"Key": "mixed.pdf"}]}, owned)
        s3_calls.add_response("delete_object", {}, {**owned, "Key": "mixed.pdf"})
        s3_calls.add_response("delete_bucket", {}, owned)
        stubs = {"s3": s3, "sts": sts}
        monkeypatch.setattr(boto3, "client", lambda service, **kw: stubs.get(service) or make(service, **kw))
        yield s3_calls
        sts_calls.assert_no_pending_responses()


def test_create_bucket_has_no_expected_bucket_owner(story):
    """Why the recorders pass no ExpectedBucketOwner to create_bucket: S3 has no such parameter there."""
    story.given("the S3 operations the recorders use")
    s3 = boto3.client("s3", region_name=REGION, aws_access_key_id="t", aws_secret_access_key="t")
    members = {op: s3.meta.service_model.operation_model(op).input_shape.members
               for op in ("CreateBucket", "PutObject", "ListObjectsV2", "DeleteObject", "DeleteBucket")}
    with story.then("CreateBucket is the only one without the parameter"):
        assert [op for op, names in members.items() if "ExpectedBucketOwner" not in names] == ["CreateBucket"]


def test_holdout_recorder_on_real_names_the_bucket_owner(story, aws):
    """The recorder of the held-out calls works, and leaves nothing in AWS."""
    story.given("the recorder, S3 and STS with canned answers")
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
        aws.assert_no_pending_responses()               # the bucket was emptied and deleted


def test_holdout_recorder_empties_the_bucket_when_a_case_stops_the_run(story, aws):
    """A run that breaks still cleans up."""
    story.given("the recorder, S3 and STS with canned answers")
    spec = importlib.util.spec_from_file_location("holdout_stop", ROOT / "tools/record_textract_holdout.py")
    holdout = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(holdout)
    with story.then("a case without a name stops the run"):
        with pytest.raises(KeyError):
            holdout.run("real", [{"op": "detect_document_text"}])        # a case without a name
    with story.then("the bucket was emptied and deleted all the same"):
        aws.assert_no_pending_responses()


def test_api_recorder_names_the_bucket_owner_and_writes_the_cases(story, pdf, aws, monkeypatch, tmp_path):
    """The recorder of the API writes the file the tests compare with."""
    story.given("the recorder in a folder of its own, S3 and STS with canned answers")
    script = ROOT / "tools/record_textract_api.py"
    (tmp_path / "tests/fixtures/api").mkdir(parents=True)      # the script writes beside the folder it is in
    monkeypatch.setattr(sys, "argv", [script.name, str(ROOT)])
    with story.when("it is run"):
        code = compile(script.read_text(), str(script), "exec")
        # another file name: coverage measures the script itself and not a file of its name in tmp_path
        exec(code, {"__name__": "__main__", "__file__": str(tmp_path / "tools" / "recorder.py")})
    with story.then("the bucket was emptied and deleted"):
        aws.assert_no_pending_responses()
    with story.then("the file has the recorded cases, with the recorded errors"):
        out = json.loads((tmp_path / "tests/fixtures/api/real_textract_api.json").read_text())
        real = json.loads((ROOT / "tests/fixtures/api/real_textract_api.json").read_text())
        assert set(out) == set(real) and out["same_token_same_job"] is True
        assert out["get_done"]["JobStatus"] == "SUCCEEDED" and out["get_page_maxresults_2"]["next"]
        for name in ("get_bad_job_id", "start_bytes_not_allowed", "analyze_bad_feature", "get_bad_next_token"):
            assert (out[name]["code"], out[name]["message"]) == (real[name]["code"], real[name]["message"])
