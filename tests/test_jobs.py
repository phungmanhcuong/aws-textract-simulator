"""Asynchronous jobs beyond the recorded calls: expiry, limits, completion messages, keys, retries.

Written as stories (mockkit): Given / When / Then."""
import json
from pathlib import Path
from urllib.parse import parse_qs

import pytest
from aws_facts import in_s3, takes_files, topic
from mockkit.story import feature

boto3 = pytest.importorskip("boto3")
from botocore.config import Config  # noqa: E402

from textract_simulator import Simulator  # noqa: E402

pytestmark = feature("Textract through boto3")

DOCX = (Path(__file__).parents[1] / "examples/invoice.docx").read_bytes()
LOC = {"S3Object": {"Bucket": "bkt", "Name": "invoice.docx"}}


INVOICE = in_s3("an invoice in S3", "invoice.docx", DOCX)


def client(**more):
    return boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t", **more)


def test_a_job_id_ends_after_seven_days(story, aws_by_http):
    """A JobId can be read for seven days."""
    with Simulator(in_progress=0) as sim:
        t = client()
        story.given(INVOICE)
        story.given("a finished job that has read it")
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        with story.when("it is read just before seven days are over"):
            sim.clock.advance(7 * 86400 - 60)
            last = t.get_document_text_detection(JobId=job)
        with story.then("its result is there"):
            assert last["JobStatus"] == "SUCCEEDED"
        with story.when("it is read just after them") as late:
            sim.clock.advance(61)
            t.get_document_text_detection(JobId=job)
        with story.then("its id is invalid"):
            assert late.raised(t.exceptions.InvalidJobIdException)


def test_a_limit_of_open_jobs(story, aws_by_http):
    """A test can limit how many jobs run at once, as an AWS account does."""
    with Simulator(job_limit=1) as sim:
        t = client()
        story.given(INVOICE)
        story.given("a limit of one job, and one job running")
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        with story.when("a second one is started") as second:
            t.start_document_text_detection(DocumentLocation=LOC)
        with story.then("it is refused"):
            assert second.raised(t.exceptions.LimitExceededException)
        with story.when("the first job has finished"):
            for _ in range(2):
                t.get_document_text_detection(JobId=job)
        with story.then("another one can start"):
            t.start_document_text_detection(DocumentLocation=LOC)
            assert len(sim.jobs) == 2


def test_the_completion_message_is_published(story, aws_by_http):
    """With an SNS client the completion message reaches the topic; a topic that fails does not fail the job."""
    story.given(INVOICE)
    story.given(topic("a topic for finished jobs", "done"))
    story.given(topic("a topic that does not exist", "broken", exists=False))
    with Simulator(sns=boto3.client("sns"), in_progress=0) as sim:
        t = client()

        def start(topic):
            return t.start_document_text_detection(DocumentLocation=LOC, JobTag="tag", NotificationChannel={
                "SNSTopicArn": f"arn:aws:sns:us-east-1:123456789012:{topic}",
                "RoleArn": "arn:aws:iam::123456789012:role/publish"})["JobId"]
        with story.when("a job with a channel has finished"):
            job = start("done")
        with story.then("its message is on the topic, as JSON"):
            sent = parse_qs(aws_by_http.verify("POST /", times=1)[0].request["body"])
            assert sent["TopicArn"] == ["arn:aws:sns:us-east-1:123456789012:done"]
            message = json.loads(sent["Message"][0])
            assert (message["JobId"], message["Status"], message["JobTag"]) == (job, "SUCCEEDED", "tag")
            assert message["DocumentLocation"] == {"S3ObjectName": "invoice.docx", "S3Bucket": "bkt"}
        with story.when("a job names the topic that does not exist"):
            got = t.get_document_text_detection(JobId=start("broken"))
        with story.then("the job is finished all the same, and the reason is kept"):
            assert got["JobStatus"] == "SUCCEEDED"
            assert "Topic does not exist" in sim.notifications[-1]["Error"]


def test_results_are_encrypted_with_the_given_key(story, aws_by_http):
    """KMSKeyId encrypts the result files; without it S3's own key does."""
    story.given(INVOICE)
    story.given(takes_files("a bucket for the results", "out", "a"))
    with Simulator(in_progress=0):
        t = client()
        with story.when("one job names a key and one does not"):
            for more in ({"KMSKeyId": "alias/mine"}, {}):
                t.start_document_text_detection(DocumentLocation=LOC, OutputConfig={"S3Bucket": "out", "S3Prefix": "a"}, **more)
        with story.then("the files of the first use that key"):
            files = [c.request for c in aws_by_http.calls if c.target.startswith("PUT /out/a/") and c.request["path"].endswith("/1")]
            how = [(f["headers"]["x-amz-server-side-encryption"], f["headers"].get("x-amz-server-side-encryption-aws-kms-key-id"))
                   for f in files]
            assert how == [("aws:kms", "alias/mine"), ("AES256", None)]


def test_retries_follow_the_client(story):
    """With retries=True a short failure is hidden by boto3's own retries, as on the wire."""
    with Simulator(retries=True) as sim:
        story.given("a client that tries again up to three times")
        t = client(config=Config(retries={"mode": "standard", "max_attempts": 3}))
        with story.when("the first two calls are throttled"):
            sim.fail_next(times=2)
            out = t.detect_document_text(Document={"Bytes": DOCX})
        with story.then("the code gets the answer of the third"):
            assert out["ResponseMetadata"]["RetryAttempts"] == 2 and len(sim.calls) == 3
        with story.when("four calls are throttled") as longer:
            sim.fail_next(times=4)
            t.detect_document_text(Document={"Bytes": DOCX})
        with story.then("that failure reaches the code"):
            assert longer.raised(t.exceptions.ProvisionedThroughputExceededException)
