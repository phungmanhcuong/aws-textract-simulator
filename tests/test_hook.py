"""The boto3 hook against what real Textract answered for the same calls (tests/fixtures/api/real_textract_api.json,
recorded with tools/record_textract_api.py on 2026-12-07). Throttled answers in that file are left out."""
import io
import json
from pathlib import Path

import pytest

boto3 = pytest.importorskip("boto3")
from textract_simulator import Simulator, view  # noqa: E402

HERE = Path(__file__).parent
REAL = json.loads((HERE / "fixtures/api/real_textract_api.json").read_text())
PDF = (HERE / "fixtures/pdf/mixed.pdf").read_bytes()          # what real Textract read: 2 pages, one scanned
TWO = (HERE / "fixtures/docx/documents/meeting_minutes.docx").read_bytes()   # 2 printed pages, read without OCR
DOCX = (HERE.parent / "examples/invoice.docx").read_bytes()


class FakeS3:
    """Stands in for an S3 client: one object, a two-page document (real Textract read mixed.pdf, also two pages; the
    simulator has no OCR for its scanned page, so a two-page .docx takes its place)."""
    def get_object(self, Bucket, Key, **kw):
        if Key != "mixed.pdf":
            raise KeyError(Key)
        return {"Body": io.BytesIO(TWO)}


def client():
    return boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")


def outcome(fn):
    try:
        r = fn()
        r.pop("ResponseMetadata", None)
        return {"ok": True, "keys": sorted(r), "JobStatus": r.get("JobStatus"), "next": "NextToken" in r}
    except boto3.exceptions.botocore.exceptions.ClientError as e:
        return {"ok": False, "code": e.response["Error"]["Code"], "message": e.response["Error"]["Message"]}


def same(name, got):
    real = REAL[name]
    keys = ("ok", "code", "message") if not real["ok"] else ("ok", "keys", "JobStatus", "next")
    return {k: real.get(k) for k in keys} == {k: got.get(k) for k in keys}


@pytest.fixture()
def tx():
    with Simulator(s3=FakeS3()) as sim:
        yield client(), sim


LOC = {"S3Object": {"Bucket": "bkt", "Name": "mixed.pdf"}}
MISSING = {"S3Object": {"Bucket": "bkt", "Name": "missing.pdf"}}


def test_errors_and_shapes_match_the_recording(tx):
    t, sim = tx
    strict = Simulator(strict=True, s3=FakeS3())
    sim.stop()
    with strict:
        assert same("analyze_docx_bytes", outcome(lambda: t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"])))
    sim.start()
    cases = {
        "analyze_empty_features": lambda: t.analyze_document(Document={"Bytes": PDF}, FeatureTypes=[]),
        "analyze_bad_feature": lambda: t.analyze_document(Document={"Bytes": PDF}, FeatureTypes=["NOPE"]),
        "analyze_missing_s3_object": lambda: t.analyze_document(Document=MISSING, FeatureTypes=["TABLES"]),
        "analyze_pdf_sync_s3": lambda: t.analyze_document(Document=LOC, FeatureTypes=["TABLES", "LAYOUT"]),
        "detect_pdf_sync": lambda: t.detect_document_text(Document={"Bytes": TWO}),     # two pages: refused
        "get_bad_job_id": lambda: t.get_document_analysis(JobId="0" * 64),
        "get_bad_job_id_text": lambda: t.get_document_text_detection(JobId="0" * 64),
        "start_missing_object": lambda: t.start_document_analysis(DocumentLocation=MISSING, FeatureTypes=["TABLES"]),
    }
    for name, fn in cases.items():
        assert same(name, outcome(fn)), name


def test_job_life_cycle_matches_the_recording(tx):
    t, sim = tx
    start = lambda: t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES", "LAYOUT"],  # noqa: E731
                                              ClientRequestToken="simtest-token-1")
    job = start()["JobId"]
    assert start()["JobId"] == job and REAL["same_token_same_job"]
    assert same("get_in_progress", outcome(lambda: t.get_document_analysis(JobId=job)))
    assert same("get_done", outcome(lambda: t.get_document_analysis(JobId=job)))
    first = t.get_document_analysis(JobId=job, MaxResults=2)
    assert same("get_page_maxresults_2", outcome(lambda: t.get_document_analysis(JobId=job, MaxResults=2)))
    assert same("get_next_page", outcome(lambda: t.get_document_analysis(JobId=job, MaxResults=2,
                                                                         NextToken=first["NextToken"])))
    assert same("get_bad_next_token", outcome(lambda: t.get_document_analysis(JobId=job, NextToken="bogus")))
    assert same("get_analysis_with_text_api", outcome(lambda: t.get_document_text_detection(JobId=job)))
    done = t.get_document_analysis(JobId=job)
    assert done["DocumentMetadata"]["Pages"] == REAL["get_done"]["meta"]["Pages"]
    assert all("Page" in b for b in done["Blocks"])


def test_docx_by_default_and_view(tx):
    t, sim = tx
    out = t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"])     # invoice.docx is one page
    v = view(out)
    assert v.pages == 1 and v.tables and v.lines
    assert sim.calls[-1][0] == "AnalyzeDocument"


def test_failures_and_job_outcomes(tx):
    t, sim = tx
    sim.fail_next("AnalyzeDocument")
    with pytest.raises(t.exceptions.ProvisionedThroughputExceededException):
        t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"])
    sim.fail_next_job("FAILED", "Unable to process the document.")
    job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
    t.get_document_text_detection(JobId=job)
    got = t.get_document_text_detection(JobId=job)
    assert got["JobStatus"] == "FAILED" and got["StatusMessage"] == "Unable to process the document."
    with pytest.raises(t.exceptions.IdempotentParameterMismatchException):
        t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="x")
        t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"], ClientRequestToken="x")


def test_fixtures(textract_client, textract_simulator):
    out = textract_client.detect_document_text(Document={"Bytes": DOCX})
    assert "DetectDocumentTextModelVersion" in out and textract_simulator.calls[0][0] == "DetectDocumentText"


def test_review_fixes(tx):
    t, sim = tx
    with pytest.raises(t.exceptions.InvalidParameterException):
        t.analyze_document(Document={"Bytes": DOCX, "S3Object": {"Bucket": "bkt", "Name": "mixed.pdf"}},
                           FeatureTypes=["TABLES"])
    with pytest.raises(t.exceptions.UnsupportedDocumentException):            # two pages, one scanned: refused first
        t.analyze_document(Document={"Bytes": PDF}, FeatureTypes=["TABLES"])
    job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], JobTag="batch-7",
                                    NotificationChannel={"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done",
                                                         "RoleArn": "arn:aws:iam::123456789012:role/textract"})["JobId"]
    t.get_document_analysis(JobId=job)
    t.get_document_analysis(JobId=job)
    assert {k: v for k, v in sim.notifications[0]["Message"].items() if k != "Timestamp"} == {"JobId": job, "Status": "SUCCEEDED", "API": "StartDocumentAnalysis",
                                               "JobTag": "batch-7",
                                               "DocumentLocation": {"S3ObjectName": "mixed.pdf", "S3Bucket": "bkt"}}
    assert len(t.get_document_analysis(JobId=job, MaxResults=5000)["Blocks"]) <= 1000


def test_r4_review_fixes(tx):
    t, sim = tx
    job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"])["JobId"]
    t.get_document_analysis(JobId=job)
    first = t.get_document_analysis(JobId=job, MaxResults=10)
    second = t.get_document_analysis(JobId=job, MaxResults=50, NextToken=first["NextToken"])     # another page size
    everything = t.get_document_analysis(JobId=job)["Blocks"]
    assert [b["Id"] for b in first["Blocks"] + second["Blocks"]] == [b["Id"] for b in everything[:60]]
    a = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES", "FORMS"], ClientRequestToken="tok")
    b = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS", "TABLES"], ClientRequestToken="tok")
    assert a["JobId"] == b["JobId"]
    assert view(iter([t.get_document_analysis(JobId=job)])).pages == 2
