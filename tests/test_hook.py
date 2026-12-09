"""The boto3 hook against what real Textract answered for the same calls (tests/fixtures/api/real_textract_api.json,
recorded with tools/record_textract_api.py on 2026-12-07). Throttled answers in that file are left out."""
import io
import json
import re
import sys
from pathlib import Path

import pytest

boto3 = pytest.importorskip("boto3")
from textract_simulator import Simulator, view  # noqa: E402
from textract_simulator.hook import NotSimulated, _pdf_pages  # noqa: E402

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


# --- what the recording does not hold: options outside the simulator, test helpers, job outcomes ----------------

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


class VersionedS3:
    """Records what get_object was asked for."""
    def __init__(self):
        self.asked = []

    def get_object(self, **kw):
        self.asked.append(kw)
        return {"Body": io.BytesIO(DOCX)}


def test_options_outside_the_simulator_raise_not_simulated(tx):
    t, sim = tx
    doc = {"Bytes": DOCX}
    cases = {
        "textract.AnalyzeExpense is not simulated": lambda: t.analyze_expense(Document=doc),
        "FeatureTypes ['QUERIES'] are not simulated": lambda: t.analyze_document(
            Document=doc, FeatureTypes=["QUERIES"], QueriesConfig={"Queries": [{"Text": "Total?"}]}),
        "FeatureTypes ['SIGNATURES'] are not simulated": lambda: t.analyze_document(
            Document=doc, FeatureTypes=["TABLES", "SIGNATURES"]),
        "AdaptersConfig is not simulated": lambda: t.analyze_document(
            Document=doc, FeatureTypes=["TABLES"],
            AdaptersConfig={"Adapters": [{"AdapterId": "0123456789ab", "Version": "1"}]}),
        "HumanLoopConfig is not simulated": lambda: t.analyze_document(
            Document=doc, FeatureTypes=["TABLES"],
            HumanLoopConfig={"HumanLoopName": "review", "FlowDefinitionArn": "arn:aws:sagemaker:us-east-1:1:flow/f"}),
        "OutputConfig is not simulated": lambda: t.start_document_text_detection(
            DocumentLocation=LOC, OutputConfig={"S3Bucket": "out"}),
        "images are not simulated": lambda: t.detect_document_text(Document={"Bytes": PNG}),
    }
    for message, call in cases.items():
        with pytest.raises(NotSimulated, match=re.escape(message)):
            call()
    assert issubclass(NotSimulated, NotImplementedError)
    assert len(sim.calls) == len(cases) and not sim.jobs          # every call is recorded, none started a job


def test_parameter_checks_of_queries_documents_and_job_names(tx):
    t, sim = tx
    invalid = t.exceptions.InvalidParameterException
    with pytest.raises(invalid, match="QueriesConfig must be used with QUERIES FeatureType"):
        t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"],
                           QueriesConfig={"Queries": [{"Text": "Total?"}]})
    with pytest.raises(invalid, match="QueriesConfig must be used with QUERIES FeatureType"):
        t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["QUERIES"])
    with pytest.raises(invalid, match="Requested document should either contain bytes or s3 object"):
        t.detect_document_text(Document={})
    with pytest.raises(invalid, match="Document Location parameter must contain valid bucket/name values"):
        t.start_document_text_detection(DocumentLocation={"S3Object": {"Bucket": "bkt"}})
    with pytest.raises(invalid, match="Request has invalid parameters"):
        t.start_document_text_detection(DocumentLocation={})
    for bad in ({"ClientRequestToken": "has space"}, {"JobTag": "no/slash"}):
        with pytest.raises(invalid, match="Request has invalid parameters"):
            t.start_document_text_detection(DocumentLocation=LOC, **bad)
    assert not sim.jobs
    with pytest.raises(t.exceptions.UnsupportedDocumentException):
        t.detect_document_text(Document={"Bytes": b"neither a document nor a picture"})


def test_s3_object_version_is_passed_on_and_any_s3_failure_is_one_answer():
    s3 = VersionedS3()
    with Simulator(s3=s3):
        t = client()
        t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx", "Version": "v7"}})
        t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})
    assert s3.asked == [{"Bucket": "bkt", "Key": "a.docx", "VersionId": "v7"}, {"Bucket": "bkt", "Key": "a.docx"}]

    class Broken:
        def get_object(self, **kw):
            raise RuntimeError("network down")
    with Simulator(s3=Broken()):
        t = client()
        with pytest.raises(t.exceptions.InvalidS3ObjectException, match="Unable to get object metadata from S3"):
            t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})


def test_default_s3_client_is_made_at_the_time_of_the_call(monkeypatch):
    made = []
    real_client = boto3.client

    def fake_client(service, *a, **kw):
        if service != "s3":
            return real_client(service, *a, **kw)
        made.append(service)
        return VersionedS3()
    monkeypatch.setattr(boto3, "client", fake_client)
    with Simulator() as sim:
        t = client()
        assert made == []
        out = t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})
    assert made == ["s3"] and sim.s3 is None and view(out).lines == view(_direct("sync")).lines


def _direct(response):
    from textract_simulator import detect_document_text
    return detect_document_text(DOCX, response)


def test_fail_next_any_operation_a_number_of_times_with_a_chosen_error(tx):
    t, sim = tx
    sim.fail_next(code="InternalServerError", message="try again", status=500, times=2)
    sim.fail_next("GetDocumentAnalysis", code="ThrottlingException", message="slow down")
    errors = []
    for _ in range(2):
        with pytest.raises(boto3.exceptions.botocore.exceptions.ClientError) as e:
            t.detect_document_text(Document={"Bytes": DOCX})
        errors.append((e.value.response["Error"]["Code"], e.value.response["Error"]["Message"],
                       e.value.response["ResponseMetadata"]["HTTPStatusCode"]))
    assert errors == [("InternalServerError", "try again", 500)] * 2
    job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"])["JobId"]   # not the failing one
    with pytest.raises(t.exceptions.ThrottlingException, match="slow down"):
        t.get_document_analysis(JobId=job)
    assert t.get_document_analysis(JobId=job)["JobStatus"] == "IN_PROGRESS"      # the failed poll did not count


def test_partial_success_job_with_warnings_and_its_notification():
    channel = {"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done", "RoleArn": "arn:aws:iam::123456789012:role/t"}
    warnings = [{"ErrorCode": "PAGE_UNREADABLE", "Pages": [2]}]
    with Simulator(s3=FakeS3(), in_progress=0) as sim:
        t = client()
        with pytest.raises(ValueError, match="status must be FAILED or PARTIAL_SUCCESS"):
            sim.fail_next_job("SUCCEEDED")
        sim.fail_next_job("PARTIAL_SUCCESS", "One page could not be read.", warnings)
        partial = t.start_document_text_detection(DocumentLocation=LOC, NotificationChannel=channel)["JobId"]
        assert [n["Message"]["Status"] for n in sim.notifications] == ["PARTIAL_SUCCESS"]    # in_progress=0: at once
        got = t.get_document_text_detection(JobId=partial)
        assert (got["JobStatus"], got["StatusMessage"], got["Warnings"]) == \
            ("PARTIAL_SUCCESS", "One page could not be read.", warnings)
        assert got["Blocks"] and "DetectDocumentTextModelVersion" in got

        sim.fail_next_job("PARTIAL_SUCCESS", "No warnings given.")
        plain = t.get_document_text_detection(JobId=t.start_document_text_detection(DocumentLocation=LOC)["JobId"])
        assert plain["JobStatus"] == "PARTIAL_SUCCESS" and "Warnings" not in plain

        sim.fail_next_job()
        failed = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"], JobTag="t1",
                                           NotificationChannel=channel)["JobId"]
        ok = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"])["JobId"]   # outcome used once
        assert t.get_document_analysis(JobId=ok)["JobStatus"] == "SUCCEEDED"
        assert t.get_document_analysis(JobId=failed)["JobStatus"] == "FAILED"
        assert len(sim.notifications) == 2                       # one per job with a channel, never twice
        last = sim.notifications[-1]
        assert (last["TopicArn"], last["RoleArn"]) == (channel["SNSTopicArn"], channel["RoleArn"])
        assert (last["Message"]["Status"], last["Message"]["API"], last["Message"]["JobTag"]) == \
            ("FAILED", "StartDocumentAnalysis", "t1")
        assert sim.notifications[0]["Message"]["API"] == "StartDocumentTextDetection"


def test_unreadable_document_fails_the_job_not_the_start_call():
    class Garbage:
        def get_object(self, **kw):
            return {"Body": io.BytesIO(b"PK\x03\x04 not really a zip")}
    with Simulator(s3=Garbage()):
        t = client()
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        assert t.get_document_text_detection(JobId=job)["JobStatus"] == "IN_PROGRESS"
        got = t.get_document_text_detection(JobId=job)
        assert (got["JobStatus"], got["StatusMessage"]) == ("FAILED", "Request has unsupported document format")
    with Simulator(s3=FakeS3(), strict=True):
        t = client()
        with pytest.raises(t.exceptions.UnsupportedDocumentException):       # strict: a .docx is refused at the start
            t.start_document_text_detection(DocumentLocation=LOC)


def test_reset_drops_jobs_tokens_failures_and_calls(tx):
    t, sim = tx
    job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="tok",
                                    NotificationChannel={"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done",
                                                         "RoleArn": "arn:aws:iam::123456789012:role/t"})["JobId"]
    t.get_document_analysis(JobId=job)
    t.get_document_analysis(JobId=job)
    sim.fail_next()
    sim.fail_next_job()
    assert sim.calls and sim.jobs and sim.notifications
    sim.reset()
    assert (sim.calls, sim.jobs, sim.notifications) == ([], {}, [])
    with pytest.raises(t.exceptions.InvalidJobIdException):
        t.get_document_analysis(JobId=job)
    again = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="tok")["JobId"]
    assert again != job                                           # the token is forgotten, as is the failure
    t.get_document_analysis(JobId=again)
    assert t.get_document_analysis(JobId=again)["JobStatus"] == "SUCCEEDED"     # and the pending job outcome


def test_start_and_stop_twice_and_clients_are_released():
    import botocore.client
    before = botocore.client.BaseClient._make_api_call
    sim = Simulator()
    assert sim.start() is sim.start()
    t = client()
    assert t.detect_document_text(Document={"Bytes": DOCX})["DocumentMetadata"]["Pages"] == 1
    assert t.__dict__["_textract_simulator"] is sim
    t.detect_document_text(Document={"Bytes": DOCX})              # attached once
    assert len(sim._clients) == 1
    sim.stop()
    sim.stop()
    assert botocore.client.BaseClient._make_api_call is before and "_textract_simulator" not in t.__dict__
    with Simulator() as other:                                    # the same client under a new simulator
        t.detect_document_text(Document={"Bytes": DOCX})
        assert len(other.calls) == 1 and len(sim.calls) == 2


def test_pdf_page_count_with_and_without_pdfplumber(monkeypatch):
    two_pages = b"%PDF-1.4\n1 0 obj<</Type /Pages /Kids [2 0 R 3 0 R] /Count 2>>endobj\n" \
                b"2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type /Page>>endobj\n"
    monkeypatch.setitem(sys.modules, "pdfplumber", None)           # as if pdfplumber were not installed
    assert _pdf_pages(PDF) == 2
    assert _pdf_pages(two_pages) == 2
    assert _pdf_pages(b"%PDF-1.4\n2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type/Page /Rotate 0>>endobj\n"
                      b"4 0 obj<</Type /Page>>endobj\n") == 3      # no /Count: the page objects are counted
    assert _pdf_pages(b"%PDF-1.4\n") == 0


def test_pdf_page_count_of_an_unreadable_pdf_is_left_to_the_reader():
    pytest.importorskip("pdfplumber")
    assert _pdf_pages(PDF) == 2
    assert _pdf_pages(b"%PDF-1.4 cut off") == 1
