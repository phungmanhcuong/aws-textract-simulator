"""The boto3 hook against what real Textract answered for the same calls (tests/fixtures/api/real_textract_api.json,
recorded with tools/record_textract_api.py on 2026-12-07). Throttled answers in that file are left out.

Written as stories (mockkit): Given / When / Then."""
import json
import re
import sys
from pathlib import Path

import pytest
from aws_facts import in_s3, not_in_s3, s3_is_unreachable
from mockkit.story import feature

boto3 = pytest.importorskip("boto3")
from textract_simulator import Simulator, view  # noqa: E402
from textract_simulator.api.files import look  # noqa: E402
from textract_simulator.hook import NotSimulated  # noqa: E402

pytestmark = feature("Textract through boto3")

HERE = Path(__file__).parent
REAL = json.loads((HERE / "fixtures/api/real_textract_api.json").read_text())
PDF = (HERE / "fixtures/pdf/mixed.pdf").read_bytes()          # what real Textract read: 2 pages, one scanned
TWO = (HERE / "fixtures/docx/documents/meeting_minutes.docx").read_bytes()   # 2 printed pages, read without OCR
DOCX = (HERE.parent / "examples/invoice.docx").read_bytes()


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


def two_pages(**more):
    """The two-page document in S3 (real Textract read mixed.pdf, also two pages; the simulator has no OCR for its
    scanned page, so a two-page .docx takes its place)."""
    return in_s3("a two-page document in S3", "mixed.pdf", TWO, **more)


@pytest.fixture()
def tx(aws_by_http):
    """A client and a simulator, with the two-page document in S3 and no missing.pdf. Not every test reads them."""
    for fact in (two_pages(lenient=True), not_in_s3("no missing.pdf", "missing.pdf", lenient=True)):
        aws_by_http.load_doc(fact.stub, fact.text)
    with Simulator() as sim:
        yield client(), sim


LOC = {"S3Object": {"Bucket": "bkt", "Name": "mixed.pdf"}}
MISSING = {"S3Object": {"Bucket": "bkt", "Name": "missing.pdf"}}


def test_errors_and_shapes_match_the_recording(story, tx):
    """Errors and response fields are those of real Textract, call by call."""
    story.given("a two-page document in S3, and the answers real Textract gave to nine calls")
    t, sim = tx
    with story.when("a .docx is sent to a simulator with strict=True") as strict:
        sim.stop()
        with Simulator(strict=True):
            strict.value = outcome(lambda: t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"]))
        sim.start()
    with story.then("it is refused as real Textract refuses it"):
        assert same("analyze_docx_bytes", strict.value)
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
    with story.when("the other eight calls are made"):
        got = {name: outcome(fn) for name, fn in cases.items()}
    with story.then("each gives the recorded error or the recorded fields"):
        assert len(got) == 8 and [name for name in got if not same(name, got[name])] == []


def test_job_life_cycle_matches_the_recording(story, tx):
    """A job goes through the states and pages real Textract showed."""
    story.given("a document in S3 and the recorded life of a job")
    t, sim = tx
    start = lambda: t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES", "LAYOUT"],  # noqa: E731
                                              ClientRequestToken="simtest-token-1")
    with story.when("it is started twice with one token"):
        job, again = start()["JobId"], start()["JobId"]
    with story.then("there is one job"):
        assert again == job and REAL["same_token_same_job"]
    with story.when("it is polled twice"):
        polls = [outcome(lambda: t.get_document_analysis(JobId=job)) for _ in range(2)]
    with story.then("the first poll says IN_PROGRESS and the next one is done"):
        assert same("get_in_progress", polls[0]) and same("get_done", polls[1])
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
    with story.when("the next call is planned to fail, and is made") as planned:
        sim.fail_next("AnalyzeDocument")
        t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["TABLES"])
    with story.then("it is a throttling error"):
        assert planned.raised(t.exceptions.ProvisionedThroughputExceededException)
    with story.when("the next job is planned to fail, and is polled twice"):
        sim.fail_next_job("FAILED", "Unable to process the document.")
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        t.get_document_text_detection(JobId=job)
        got = t.get_document_text_detection(JobId=job)
    with story.then("it is FAILED, with the message"):
        assert got["JobStatus"] == "FAILED" and got["StatusMessage"] == "Unable to process the document."
    t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"], ClientRequestToken="x")
    with story.when("a token is used again for a different request") as reused:
        t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["FORMS"], ClientRequestToken="x")
    with story.then("it is a mismatch"):
        assert reused.raised(t.exceptions.IdempotentParameterMismatchException)


def test_fixtures(story, textract_client, textract_simulator):
    """The fixtures textract_client and textract_simulator belong together."""
    story.given("the two fixtures")
    with story.when("a document is read through the client"):
        out = textract_client.detect_document_text(Document={"Bytes": DOCX})
    with story.then("there is an answer, and the simulator has seen the call"):
        assert "DetectDocumentTextModelVersion" in out and textract_simulator.calls[0][0] == "DetectDocumentText"


def test_review_fixes(story, tx):
    """Bytes win over an S3 object, a long PDF is refused; a finished job is announced once."""
    story.given("a client and a document in S3")
    t, sim = tx
    with story.when("one call has both bytes and an S3 object"):
        out = t.analyze_document(Document={"Bytes": DOCX, "S3Object": {"Bucket": "bkt", "Name": "mixed.pdf"}},
                                 FeatureTypes=["TABLES"])
    with story.then("the bytes are read, as on real Textract"):
        assert out["DocumentMetadata"] == {"Pages": 1}            # the object has two pages
    with story.when("a PDF of two pages is sent in a direct call") as direct:
        t.analyze_document(Document={"Bytes": PDF}, FeatureTypes=["TABLES"])
    with story.then("it is refused"):
        assert direct.raised(t.exceptions.UnsupportedDocumentException)            # two pages, one scanned: refused first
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

# one white point
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108000000003a7e9b550000000a49444154789c63f80f0001010100"
                    "1bb6ee560000000049454e44ae426082")


def test_options_outside_the_simulator_raise_not_simulated(story, tx, no_ocr, monkeypatch):
    """An option that is not simulated never returns a guess."""
    story.given("an operation a newer boto3 could have, and an image without the OCR package")
    t, sim = tx
    monkeypatch.delattr("textract_simulator.api.adapters.Adapters._op_ListAdapters")
    cases = {
        "textract.ListAdapters is not simulated": lambda: t.list_adapters(),
        "Pictures and scanned pages need ocr_images=": lambda: t.detect_document_text(Document={"Bytes": PNG}),
    }
    for message, call in cases.items():
        with story.when(f"the call is made that ends in: {message}") as asked:
            call()
        with story.then("it raises NotSimulated and names what is missing"):
            assert asked.raised(NotSimulated, match=re.escape(message))
    with story.then("NotSimulated is a NotImplementedError"):
        assert issubclass(NotSimulated, NotImplementedError)
    with story.then("the calls are kept, and none started a job"):
        assert len(sim.calls) == len(cases) and not sim.jobs          # every call is recorded, none started a job


def test_parameter_checks_of_queries_documents_and_job_names(story, tx):
    """Wrong parameters give Textract's own messages."""
    story.given("a client")
    t, sim = tx
    invalid = t.exceptions.InvalidParameterException
    start = t.start_document_text_detection
    both, place = "QueriesConfig must be used with QUERIES FeatureType", "Document Location parameter must contain valid bucket/name values"
    for what, message, call in (
        ("queries come without the feature QUERIES", both, lambda: t.analyze_document(
            Document={"Bytes": DOCX}, FeatureTypes=["TABLES"], QueriesConfig={"Queries": [{"Text": "Total?"}]})),
        ("the feature QUERIES comes without queries", both, lambda: t.analyze_document(Document={"Bytes": DOCX}, FeatureTypes=["QUERIES"])),
        ("a document has neither bytes nor an S3 object", "Requested document should either contain bytes or s3 object",
         lambda: t.detect_document_text(Document={})),
        ("an S3 object has no name", place, lambda: start(DocumentLocation={"S3Object": {"Bucket": "bkt"}})),
        ("a location is empty", place, lambda: start(DocumentLocation={})),
        ("a token has a space", "Request has invalid parameters", lambda: start(DocumentLocation=LOC, ClientRequestToken="has space")),
        ("a tag has a slash", "Request has invalid parameters", lambda: start(DocumentLocation=LOC, JobTag="no/slash")),
    ):
        with story.when(what) as asked:
            call()
        with story.then(f"the answer is: {message}"):
            assert asked.raised(invalid, match=message)
    with story.then("no job was started"):
        assert not sim.jobs
    with story.when("something is sent that is no document") as asked:
        t.detect_document_text(Document={"Bytes": b"neither a document nor a picture"})
    with story.then("it is unsupported"):
        assert asked.raised(t.exceptions.UnsupportedDocumentException)


def test_s3_object_version_is_passed_on(story, aws_by_http):
    """The version of an S3 object that a request names is the one that is read."""
    story.given(in_s3("version v7 of a document in S3 has one page", "a.docx", DOCX, version="v7", times=1))
    story.given(in_s3("its latest version has two", "a.docx", TWO, times=1))
    with Simulator(in_progress=0):
        t = client()
        with story.when("a document is read with and without a version") as read:
            old = t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx", "Version": "v7"}})
            job = t.start_document_text_detection(DocumentLocation={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})["JobId"]
            read.value = [old, t.get_document_text_detection(JobId=job)]
    with story.then("each read got its version"):
        assert [r["DocumentMetadata"]["Pages"] for r in read.value] == [1, 2]
    with story.then("S3 was asked twice, once for each"):
        assert [c.request["query"].get("versionId") for c in aws_by_http.verify("GET /bkt/a.docx", times=2)] == ["v7", None]


@pytest.mark.parametrize("problem", [not_in_s3("the object is not in S3", "a.docx"), s3_is_unreachable("S3 cannot be reached")],
                         ids=["no such object", "network down"])
def test_any_s3_failure_is_one_answer(story, aws_by_http, problem):
    """Every S3 problem is one Textract error."""
    story.given(problem)
    with Simulator():
        t = client()
        with story.when("a document there is read") as read:
            t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})
        with story.then("Textract cannot get the object"):
            assert read.raised(t.exceptions.InvalidS3ObjectException, match="Unable to get object metadata from S3")


def test_default_s3_client_is_made_at_the_time_of_the_call(story, aws_by_http, monkeypatch):
    """Without a setting, documents are read through boto3's S3, for example from aws-s3-simulator."""
    story.given(in_s3("a document in S3", "a.docx", DOCX))
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "http://127.0.0.1:9")            # nothing answers there
    with Simulator() as sim:
        t = client()
        story.given("the address of S3 is known only after the simulator has started")
        monkeypatch.setenv("AWS_ENDPOINT_URL_S3", aws_by_http.url)
        with story.when("the document is read"):
            out = t.detect_document_text(Document={"S3Object": {"Bucket": "bkt", "Name": "a.docx"}})
    with story.then("the S3 client was made then, not before, and the answer is that of the document"):
        aws_by_http.verify("GET /bkt/a.docx", times=1)
        assert sim.s3 is None and view(out).lines == view(_direct("sync")).lines


def _direct(response):
    from textract_simulator import detect_document_text
    return detect_document_text(DOCX, response)


def test_fail_next_any_operation_a_number_of_times_with_a_chosen_error(story, tx):
    """A test chooses which call fails, how often and with what."""
    story.given("two failures of any call and one of GetDocumentAnalysis are planned")
    t, sim = tx
    sim.fail_next(code="InternalServerError", message="try again", status=500, times=2)
    sim.fail_next("GetDocumentAnalysis", code="ThrottlingException", message="slow down")
    for nth in ("first", "second"):
        with story.when(f"a document is read for the {nth} time") as read:
            t.detect_document_text(Document={"Bytes": DOCX})
        with story.then("it fails with the chosen error"):
            assert read.raised(boto3.exceptions.botocore.exceptions.ClientError)
            answer = read.error.response
            assert (answer["Error"]["Code"], answer["Error"]["Message"], answer["ResponseMetadata"]["HTTPStatusCode"]) == \
                ("InternalServerError", "try again", 500)
    with story.when("a job is started"):
        started = t.start_document_analysis(DocumentLocation=LOC, FeatureTypes=["TABLES"])
    with story.then("it is not hit by the third failure"):
        job = started["JobId"]                                                       # not the failing operation
    with story.when("the job is polled") as poll:
        t.get_document_analysis(JobId=job)
    with story.then("the poll is throttled once, and that poll does not count"):
        assert poll.raised(t.exceptions.ThrottlingException, match="slow down")
        assert t.get_document_analysis(JobId=job)["JobStatus"] == "IN_PROGRESS"      # the failed poll did not count


def test_partial_success_job_with_warnings_and_its_notification(story, aws_by_http):
    """A job can end as PARTIAL_SUCCESS or FAILED, and each job is announced once."""
    story.given(two_pages())
    story.given("warnings about page 2, a notification channel, and a simulator whose jobs finish at once")
    channel = {"SNSTopicArn": "arn:aws:sns:us-east-1:123456789012:done", "RoleArn": "arn:aws:iam::123456789012:role/t"}
    warnings = [{"ErrorCode": "PAGE_UNREADABLE", "Pages": [2]}]
    with Simulator(in_progress=0) as sim:
        t = client()
        with story.when("SUCCEEDED is planned") as planned:
            sim.fail_next_job("SUCCEEDED")
        with story.then("that is refused: it is the normal outcome"):
            assert planned.raised(ValueError, match="status must be FAILED or PARTIAL_SUCCESS")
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


def test_unreadable_document_fails_the_job_not_the_start_call(story, aws_by_http):
    """As on Textract, a broken document shows when the job is read."""
    story.given(in_s3("a file in S3 that is no document", "broken.docx", b"PK\x03\x04 not really a zip"))
    story.given(two_pages())
    with Simulator():
        t = client()
        with story.when("a job on the broken file is started and polled twice"):
            job = t.start_document_text_detection(DocumentLocation={"S3Object": {"Bucket": "bkt", "Name": "broken.docx"}})["JobId"]
            first, got = t.get_document_text_detection(JobId=job), t.get_document_text_detection(JobId=job)
    with story.then("it starts and ends as FAILED, with the reason"):
        assert first["JobStatus"] == "IN_PROGRESS"
        assert (got["JobStatus"], got["StatusMessage"]) == ("FAILED", "INVALID_IMAGE_TYPE")
    with Simulator(strict=True, in_progress=0):
        t = client()
        with story.when("a job on a good .docx runs with strict=True"):
            job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
            got = t.get_document_text_detection(JobId=job)
    with story.then("it fails the same way, as on real Textract"):
        assert got["StatusMessage"] == "INVALID_IMAGE_TYPE"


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
    with story.then("calls, jobs and messages are gone"):
        assert (sim.calls, sim.jobs, sim.notifications) == ([], {}, [])
    with story.when("the old job is read") as old:
        t.get_document_analysis(JobId=job)
    with story.then("its id is unknown"):
        assert old.raised(t.exceptions.InvalidJobIdException)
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
    no_count = b"%PDF-1.4\n2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type/Page /Rotate 0>>endobj\n4 0 obj<</Type /Page>>endobj\n"
    with story.when("PDFs with a page tree, without a count in it, and without pages are looked at"):
        pages = [look(data).pages for data in (PDF, two_pages, no_count, b"%PDF-1.4\n")]
    with story.then("pages are counted from the page tree"):
        assert pages[:2] == [2, 2]
    with story.then("without a count in the tree the page objects are counted"):
        assert pages[2] == 3
    with story.then("an empty PDF has none"):
        assert pages[3] == 0


def test_an_unreadable_pdf_is_known_as_broken(story):
    """A PDF that is cut off is reported as broken before any text is read."""
    pytest.importorskip("pdfplumber")
    story.given("a good PDF and one that is cut off, and pdfplumber is installed")
    with story.when("both are looked at"):
        good, cut = look(PDF), look(b"%PDF-1.4 cut off")
    with story.then("the good one has its 2 pages"):
        assert (good.pages, good.problem) == (2, "")
    with story.then("the one that is cut off is broken"):
        assert cut.problem == "broken"
