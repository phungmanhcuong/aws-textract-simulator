"""The boto3 hook against what real Textract answered for the same calls (tests/fixtures/api/real_textract_api.json,
recorded with tools/record_textract_api.py on 2026-12-07). Throttled answers in that file are left out.

Written as stories (mockkit): Given / When / Then."""
import io
import json
import re
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

boto3 = pytest.importorskip("boto3")
from textract_simulator import Simulator, view  # noqa: E402
from textract_simulator.hook import NotSimulated, _pdf_pages  # noqa: E402

pytestmark = feature("Textract through boto3")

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


def test_errors_and_shapes_match_the_recording(story, tx):
    """Errors and response fields are those of real Textract, call by call."""
    story.given("a two-page document in S3, and the answers real Textract gave to nine calls")
    t, sim = tx
    with story.then("with strict=True a .docx is refused as real Textract refuses it"):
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
    with story.then("every other call gives the recorded error or the recorded fields"):
        for name, fn in cases.items():
            assert same(name, outcome(fn)), name


def test_job_life_cycle_matches_the_recording(story, tx):
    """A job goes through the states and pages real Textract showed."""
    story.given("a document in S3 and the recorded life of a job")
    t, sim = tx
    start = lambda: t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES", "LAYOUT"],  # noqa: E731
                                              ClientRequestToken="simtest-token-1")
    with story.then("starting twice with one token gives one job"):
        job = start()["JobId"]
        assert start()["JobId"] == job and REAL["same_token_same_job"]
    with story.then("the first poll says IN_PROGRESS and the next one is done"):
        assert same("get_in_progress", outcome(lambda: t.get_document_analysis(JobId=job)))
        assert same("get_done", outcome(lambda: t.get_document_analysis(JobId=job)))
    with story.then("pages, tokens and a wrong token are as recorded"):
        first = t.get_document_analysis(JobId=job, MaxResults=2)
        assert same("get_page_maxresults_2", outcome(lambda: t.get_document_analysis(JobId=job, MaxResults=2)))
        assert same("get_next_page", outcome(lambda: t.get_document_analysis(JobId=job, MaxResults=2,
                                                                             NextToken=first["NextToken"])))
        assert same("get_bad_next_token", outcome(lambda: t.get_document_analysis(JobId=job, NextToken="bogus")))
    with story.then("the job cannot be read with the text API"):
        assert same("get_analysis_with_text_api", outcome(lambda: t.get_document_text_detection(JobId=job)))
    with story.then("the page count is the real one, and every block names its page"):
        done = t.get_document_analysis(JobId=job)
        assert done["DocumentMetadata"]["Pages"] == REAL["get_done"]["meta"]["Pages"]
        assert all("Page" in b for b in done["Blocks"])


def test_docx_by_default_and_view(story, tx):
    """A .docx can be sent where Textract takes a PDF, and view() reads the answer."""
    story.given("an invoice as .docx")
    t, sim = tx
    with story.when("it is analysed for tables"):
        out = t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"])     # invoice.docx is one page
    with story.then("view() finds one page with a table and lines"):
        v = view(out)
        assert v.pages == 1 and v.tables and v.lines
    with story.then("the simulator kept the call"):
        assert sim.calls[-1][0] == "AnalyzeDocument"


def test_failures_and_job_outcomes(story, tx):
    """Throttling, a failed job and a reused token can be tested without AWS."""
    story.given("a client and a simulator")
    t, sim = tx
    with story.then("a planned failure is a throttling error"):
        sim.fail_next("AnalyzeDocument")
        with pytest.raises(t.exceptions.ProvisionedThroughputExceededException):
            t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"])
    with story.when("the next job is planned to fail, and is polled twice"):
        sim.fail_next_job("FAILED", "Unable to process the document.")
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        t.get_document_text_detection(JobId=job)
        got = t.get_document_text_detection(JobId=job)
    with story.then("it is FAILED, with the message"):
        assert got["JobStatus"] == "FAILED" and got["StatusMessage"] == "Unable to process the document."
    with story.then("one token for two different requests is a mismatch"):
        with pytest.raises(t.exceptions.IdempotentParameterMismatchException):
            t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="x")
            t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"], ClientRequestToken="x")


def test_fixtures(story, textract_client, textract_simulator):
    """The fixtures textract_client and textract_simulator belong together."""
    story.given("the two fixtures")
    with story.when("a document is read through the client"):
        out = textract_client.detect_document_text(Document={"Bytes": DOCX})
    with story.then("there is an answer, and the simulator has seen the call"):
        assert "DetectDocumentTextModelVersion" in out and textract_simulator.calls[0][0] == "DetectDocumentText"


def test_review_fixes(story, tx):
    """Bytes and S3 object together are refused, a long PDF too; a finished job is announced once."""
    story.given("a client and a document in S3")
    t, sim = tx
    with story.then("bytes and an S3 object in one call are refused"):
        with pytest.raises(t.exceptions.InvalidParameterException):
            t.analyze_document(Document={"Bytes": DOCX, "S3Object": {"Bucket": "bkt", "Name": "mixed.pdf"}},
                               FeatureTypes=["TABLES"])
    with story.then("a PDF of two pages is refused in a direct call"):
        with pytest.raises(t.exceptions.UnsupportedDocumentException):            # two pages, one scanned: refused first
            t.analyze_document(Document={"Bytes": PDF}, FeatureTypes=["TABLES"])
    with story.when("a job with a tag and a notification channel is polled until it is done"):
        job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], JobTag="batch-7",
                                        NotificationChannel={"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done",
                                                             "RoleArn": "arn:aws:iam::123456789012:role/textract"})["JobId"]
        t.get_document_analysis(JobId=job)
        t.get_document_analysis(JobId=job)
    with story.then("one message tells job, status, tag and document"):
        assert {k: v for k, v in sim.notifications[0]["Message"].items() if k != "Timestamp"} == {"JobId": job, "Status": "SUCCEEDED", "API": "StartDocumentAnalysis",
                                                   "JobTag": "batch-7",
                                                   "DocumentLocation": {"S3ObjectName": "mixed.pdf", "S3Bucket": "bkt"}}
    with story.then("a page of results never holds more than 1000 blocks"):
        assert len(t.get_document_analysis(JobId=job, MaxResults=5000)["Blocks"]) <= 1000


def test_r4_review_fixes(story, tx):
    """Page sizes may change between two pages, and the order of the features does not matter."""
    story.given("a finished job")
    t, sim = tx
    job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"])["JobId"]
    t.get_document_analysis(JobId=job)
    with story.when("its results are read 10 blocks at first, then 50"):
        first = t.get_document_analysis(JobId=job, MaxResults=10)
        second = t.get_document_analysis(JobId=job, MaxResults=50, NextToken=first["NextToken"])     # another page size
    with story.then("no block is missing or doubled"):
        everything = t.get_document_analysis(JobId=job)["Blocks"]
        assert [b["Id"] for b in first["Blocks"] + second["Blocks"]] == [b["Id"] for b in everything[:60]]
    with story.then("one token with the same features in another order is the same job"):
        a = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES", "FORMS"], ClientRequestToken="tok")
        b = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS", "TABLES"], ClientRequestToken="tok")
        assert a["JobId"] == b["JobId"]
    with story.then("view() takes an iterator of pages"):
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


def test_options_outside_the_simulator_raise_not_simulated(story, tx):
    """An option that is not simulated never returns a guess."""
    story.given("calls with operations, features and options outside the simulator, and an image")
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
    with story.then("each one raises NotSimulated and names what is missing"):
        for message, call in cases.items():
            with pytest.raises(NotSimulated, match=re.escape(message)):
                call()
    with story.then("NotSimulated is a NotImplementedError"):
        assert issubclass(NotSimulated, NotImplementedError)
    with story.then("the calls are kept, and none started a job"):
        assert len(sim.calls) == len(cases) and not sim.jobs          # every call is recorded, none started a job


def test_parameter_checks_of_queries_documents_and_job_names(story, tx):
    """Wrong parameters give Textract's own messages."""
    story.given("a client")
    t, sim = tx
    invalid = t.exceptions.InvalidParameterException
    with story.then("queries need the feature QUERIES, and the feature needs queries"):
        with pytest.raises(invalid, match="QueriesConfig must be used with QUERIES FeatureType"):
            t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"],
                               QueriesConfig={"Queries": [{"Text": "Total?"}]})
        with pytest.raises(invalid, match="QueriesConfig must be used with QUERIES FeatureType"):
            t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["QUERIES"])
    with story.then("a document needs bytes or a complete S3 object"):
        with pytest.raises(invalid, match="Requested document should either contain bytes or s3 object"):
            t.detect_document_text(Document={})
        with pytest.raises(invalid, match="Document Location parameter must contain valid bucket/name values"):
            t.start_document_text_detection(DocumentLocation={"S3Object": {"Bucket": "bkt"}})
        with pytest.raises(invalid, match="Request has invalid parameters"):
            t.start_document_text_detection(DocumentLocation={})
    with story.then("a token or tag with other characters is refused"):
        for bad in ({"ClientRequestToken": "has space"}, {"JobTag": "no/slash"}):
            with pytest.raises(invalid, match="Request has invalid parameters"):
                t.start_document_text_detection(DocumentLocation=LOC, **bad)
    with story.then("no job was started"):
        assert not sim.jobs
    with story.then("something that is no document is unsupported"):
        with pytest.raises(t.exceptions.UnsupportedDocumentException):
            t.detect_document_text(Document={"Bytes": b"neither a document nor a picture"})


def test_s3_object_version_is_passed_on_and_any_s3_failure_is_one_answer(story):
    """The version of an S3 object is read, and every S3 problem is one Textract error."""
    story.given("an S3 client that records what it is asked for")
    s3 = VersionedS3()
    with story.when("a document is read with and without a version"):
        with Simulator(s3=s3):
            t = client()
            t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx", "Version": "v7"}})
            t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})
    with story.then("both reads reached S3 as given"):
        assert s3.asked == [{"Bucket": "bkt", "Key": "a.docx", "VersionId": "v7"}, {"Bucket": "bkt", "Key": "a.docx"}]
    class Broken:
        def get_object(self, **kw):
            raise RuntimeError("network down")
    with story.then("when S3 fails, Textract cannot get the object"):
        with Simulator(s3=Broken()):
            t = client()
            with pytest.raises(t.exceptions.InvalidS3ObjectException, match="Unable to get object metadata from S3"):
                t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})


def test_default_s3_client_is_made_at_the_time_of_the_call(story, monkeypatch):
    """Without a setting, documents are read through boto3's S3, for example from aws-s3-simulator."""
    story.given("boto3 whose S3 client is a fake")
    made = []
    real_client = boto3.client

    def fake_client(service, *a, **kw):
        if service != "s3":
            return real_client(service, *a, **kw)
        made.append(service)
        return VersionedS3()
    monkeypatch.setattr(boto3, "client", fake_client)
    with story.when("a document in S3 is read"):
        with Simulator() as sim:
            t = client()
            assert made == []
            out = t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})
    with story.then("the S3 client was made then, not before, and the answer is that of the document"):
        assert made == ["s3"] and sim.s3 is None and view(out).lines == view(_direct("sync")).lines


def _direct(response):
    from textract_simulator import detect_document_text
    return detect_document_text(DOCX, response)


def test_fail_next_any_operation_a_number_of_times_with_a_chosen_error(story, tx):
    """A test chooses which call fails, how often and with what."""
    story.given("two failures of any call and one of GetDocumentAnalysis are planned")
    t, sim = tx
    sim.fail_next(code="InternalServerError", message="try again", status=500, times=2)
    sim.fail_next("GetDocumentAnalysis", code="ThrottlingException", message="slow down")
    with story.when("a document is read twice"):
        errors = []
        for _ in range(2):
            with pytest.raises(boto3.exceptions.botocore.exceptions.ClientError) as e:
                t.detect_document_text(Document={"Bytes": DOCX})
            errors.append((e.value.response["Error"]["Code"], e.value.response["Error"]["Message"],
                           e.value.response["ResponseMetadata"]["HTTPStatusCode"]))
    with story.then("both calls fail with the chosen error"):
        assert errors == [("InternalServerError", "try again", 500)] * 2
    with story.then("another operation is not hit by the third failure"):
        job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"])["JobId"]   # not the failing one
    with story.then("the poll is throttled once, and that poll does not count"):
        with pytest.raises(t.exceptions.ThrottlingException, match="slow down"):
            t.get_document_analysis(JobId=job)
        assert t.get_document_analysis(JobId=job)["JobStatus"] == "IN_PROGRESS"      # the failed poll did not count


def test_partial_success_job_with_warnings_and_its_notification(story):
    """A job can end as PARTIAL_SUCCESS or FAILED, and each job is announced once."""
    story.given("warnings about page 2, a notification channel, and a simulator whose jobs finish at once")
    channel = {"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done", "RoleArn": "arn:aws:iam::123456789012:role/t"}
    warnings = [{"ErrorCode": "PAGE_UNREADABLE", "Pages": [2]}]
    with Simulator(s3=FakeS3(), in_progress=0) as sim:
        t = client()
        with story.then("SUCCEEDED cannot be planned: it is the normal outcome"):
            with pytest.raises(ValueError, match="status must be FAILED or PARTIAL_SUCCESS"):
                sim.fail_next_job("SUCCEEDED")
        with story.when("a job is planned to end as PARTIAL_SUCCESS"):
            sim.fail_next_job("PARTIAL_SUCCESS", "One page could not be read.", warnings)
            partial = t.start_document_text_detection(DocumentLocation=LOC, NotificationChannel=channel)["JobId"]
        with story.then("it is announced at once, and the answer has message, warnings and blocks"):
            assert [n["Message"]["Status"] for n in sim.notifications] == ["PARTIAL_SUCCESS"]    # in_progress=0: at once
            got = t.get_document_text_detection(JobId=partial)
            assert (got["JobStatus"], got["StatusMessage"], got["Warnings"]) == \
                ("PARTIAL_SUCCESS", "One page could not be read.", warnings)
            assert got["Blocks"] and "DetectDocumentTextModelVersion" in got
        with story.then("without warnings the field is left out"):
            sim.fail_next_job("PARTIAL_SUCCESS", "No warnings given.")
            plain = t.get_document_text_detection(JobId=t.start_document_text_detection(DocumentLocation=LOC)["JobId"])
            assert plain["JobStatus"] == "PARTIAL_SUCCESS" and "Warnings" not in plain
        with story.when("one job is planned to fail, and another is started after it"):
            sim.fail_next_job()
            failed = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"], JobTag="t1",
                                               NotificationChannel=channel)["JobId"]
            ok = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"])["JobId"]   # outcome used once
        with story.then("only the first one failed"):
            assert t.get_document_analysis(JobId=ok)["JobStatus"] == "SUCCEEDED"
            assert t.get_document_analysis(JobId=failed)["JobStatus"] == "FAILED"
        with story.then("each job with a channel has one message, with its API and tag"):
            assert len(sim.notifications) == 2                       # one per job with a channel, never twice
            last = sim.notifications[-1]
            assert (last["TopicArn"], last["RoleArn"]) == (channel["SNSTopicArn"], channel["RoleArn"])
            assert (last["Message"]["Status"], last["Message"]["API"], last["Message"]["JobTag"]) == \
                ("FAILED", "StartDocumentAnalysis", "t1")
            assert sim.notifications[0]["Message"]["API"] == "StartDocumentTextDetection"


def test_unreadable_document_fails_the_job_not_the_start_call(story):
    """As on Textract, a broken document shows when the job is read."""
    story.given("a file in S3 that is no document")
    class Garbage:
        def get_object(self, **kw):
            return {"Body": io.BytesIO(b"PK\x03\x04 not really a zip")}
    with story.then("the job starts and ends as FAILED, with the reason"):
        with Simulator(s3=Garbage()):
            t = client()
            job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
            assert t.get_document_text_detection(JobId=job)["JobStatus"] == "IN_PROGRESS"
            got = t.get_document_text_detection(JobId=job)
            assert (got["JobStatus"], got["StatusMessage"]) == ("FAILED", "Request has unsupported document format")
    with story.then("with strict=True a .docx is refused at the start"):
        with Simulator(s3=FakeS3(), strict=True):
            t = client()
            with pytest.raises(t.exceptions.UnsupportedDocumentException):       # strict: a .docx is refused at the start
                t.start_document_text_detection(DocumentLocation=LOC)


def test_reset_drops_jobs_tokens_failures_and_calls(story, tx):
    """reset() empties the simulator between two parts of a test."""
    story.given("a simulator with a finished job, a message and planned failures")
    t, sim = tx
    job = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="tok",
                                    NotificationChannel={"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done",
                                                         "RoleArn": "arn:aws:iam::123456789012:role/t"})["JobId"]
    t.get_document_analysis(JobId=job)
    t.get_document_analysis(JobId=job)
    sim.fail_next()
    sim.fail_next_job()
    assert sim.calls and sim.jobs and sim.notifications
    with story.when("it is reset"):
        sim.reset()
    with story.then("calls, jobs and messages are gone, and the job id is unknown"):
        assert (sim.calls, sim.jobs, sim.notifications) == ([], {}, [])
        with pytest.raises(t.exceptions.InvalidJobIdException):
            t.get_document_analysis(JobId=job)
    with story.then("the token starts a new job, which succeeds"):
        again = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="tok")["JobId"]
        assert again != job                                           # the token is forgotten, as is the failure
        t.get_document_analysis(JobId=again)
        assert t.get_document_analysis(JobId=again)["JobStatus"] == "SUCCEEDED"     # and the pending job outcome


def test_start_and_stop_twice_and_clients_are_released(story):
    """After the test boto3 is as it was, however often start and stop are called."""
    story.given("a simulator that is started twice")
    import botocore.client
    before = botocore.client.BaseClient._make_api_call
    sim = Simulator()
    assert sim.start() is sim.start()
    with story.then("it answers a client, which is attached once"):
        t = client()
        assert t.detect_document_text(Document={"Bytes": DOCX})["DocumentMetadata"]["Pages"] == 1
        assert t.__dict__["_textract_simulator"] is sim
        t.detect_document_text(Document={"Bytes": DOCX})              # attached once
        assert len(sim._clients) == 1
    with story.when("it is stopped twice"):
        sim.stop()
        sim.stop()
    with story.then("botocore and the client are as before"):
        assert botocore.client.BaseClient._make_api_call is before and "_textract_simulator" not in t.__dict__
    with story.then("another simulator can answer the same client"):
        with Simulator() as other:                                    # the same client under a new simulator
            t.detect_document_text(Document={"Bytes": DOCX})
            assert len(other.calls) == 1 and len(sim.calls) == 2


def test_pdf_page_count_with_and_without_pdfplumber(story, monkeypatch):
    """The number of pages of a PDF is known without pdfplumber."""
    story.given("a machine without pdfplumber")
    two_pages = b"%PDF-1.4\n1 0 obj<</Type /Pages /Kids [2 0 R 3 0 R] /Count 2>>endobj\n" \
                b"2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type /Page>>endobj\n"
    monkeypatch.setitem(sys.modules, "pdfplumber", None)           # as if pdfplumber were not installed
    with story.then("pages are counted from the page tree"):
        assert _pdf_pages(PDF) == 2
        assert _pdf_pages(two_pages) == 2
    with story.then("without a count in the tree the page objects are counted"):
        assert _pdf_pages(b"%PDF-1.4\n2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type/Page /Rotate 0>>endobj\n"
                          b"4 0 obj<</Type /Page>>endobj\n") == 3      # no /Count: the page objects are counted
    with story.then("an empty PDF has none"):
        assert _pdf_pages(b"%PDF-1.4\n") == 0


def test_pdf_page_count_of_an_unreadable_pdf_is_left_to_the_reader(story):
    """A broken PDF passes the page check, so the reader can say what is wrong."""
    story.given("pdfplumber is installed")
    pytest.importorskip("pdfplumber")
    with story.then("a good PDF has its 2 pages"):
        assert _pdf_pages(PDF) == 2
    with story.then("one that is cut off counts as 1"):
        assert _pdf_pages(b"%PDF-1.4 cut off") == 1
