"""Asynchronous jobs beyond the recorded calls: expiry, limits, completion messages, keys, retries.

Written as stories (mockkit): Given / When / Then."""
import io
import json
from pathlib import Path

import pytest
from mockkit.story import feature

boto3 = pytest.importorskip("boto3")
from botocore.config import Config  # noqa: E402

from textract_simulator import Simulator  # noqa: E402

pytestmark = feature("Textract through boto3")

DOCX = (Path(__file__).parents[1] / "examples/invoice.docx").read_bytes()
LOC = {"S3Object": {"Bucket": "bkt", "Name": "invoice.docx"}}


class Bucket:
    def __init__(self):
        self.puts = {}

    def get_object(self, **kw):
        return {"Body": io.BytesIO(DOCX)}

    def put_object(self, **kw):
        if kw["Bucket"] != "out":
            raise KeyError("NoSuchBucket")
        self.puts[kw["Key"]] = kw


def client(**more):
    return boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t", **more)


def test_a_job_id_ends_after_seven_days(story):
    """A JobId can be read for seven days."""
    with Simulator(s3=Bucket(), in_progress=0) as sim:
        t = client()
        story.given("a finished job")
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        with story.then("it can be read just before the seven days are over"):
            sim.clock.advance(7 * 86400 - 60)
            assert t.get_document_text_detection(JobId=job)["JobStatus"] == "SUCCEEDED"
        with story.then("after them its id is invalid"):
            sim.clock.advance(61)
            with pytest.raises(t.exceptions.InvalidJobIdException):
                t.get_document_text_detection(JobId=job)


def test_a_limit_of_open_jobs(story):
    """A test can limit how many jobs run at once, as an AWS account does."""
    with Simulator(s3=Bucket(), job_limit=1) as sim:
        t = client()
        story.given("a limit of one job, and one job running")
        job = t.start_document_text_detection(DocumentLocation=LOC)["JobId"]
        with story.then("a second start is refused"):
            with pytest.raises(t.exceptions.LimitExceededException):
                t.start_document_text_detection(DocumentLocation=LOC)
        with story.when("the first job has finished"):
            for _ in range(2):
                t.get_document_text_detection(JobId=job)
        with story.then("another one can start"):
            t.start_document_text_detection(DocumentLocation=LOC)
            assert len(sim.jobs) == 2


def test_the_completion_message_is_published(story):
    """With an SNS client the completion message reaches the topic; a topic that fails does not fail the job."""
    sent = []

    class Topic:
        def publish(self, **kw):
            if "broken" in kw["TopicArn"]:
                raise RuntimeError("no such topic")
            sent.append(kw)

    with Simulator(s3=Bucket(), sns=Topic(), in_progress=0) as sim:
        t = client()

        def start(topic):
            return t.start_document_text_detection(DocumentLocation=LOC, JobTag="tag", NotificationChannel={
                "SNSTopicArn": f"arn:aws:sns:us-east-1:123456789012:{topic}",
                "RoleArn": "arn:aws:iam::123456789012:role/publish"})["JobId"]
        with story.when("a job with a channel has finished"):
            job = start("done")
        with story.then("its message is on the topic, as JSON"):
            message = json.loads(sent[0]["Message"])
            assert (message["JobId"], message["Status"], message["JobTag"]) == (job, "SUCCEEDED", "tag")
            assert message["DocumentLocation"] == {"S3ObjectName": "invoice.docx", "S3Bucket": "bkt"}
        with story.then("a topic that cannot be reached leaves the job finished, and the reason is kept"):
            assert t.get_document_text_detection(JobId=start("broken"))["JobStatus"] == "SUCCEEDED"
            assert "no such topic" in sim.notifications[-1]["Error"]


def test_results_are_encrypted_with_the_given_key(story):
    """KMSKeyId encrypts the result files; without it S3's own key does."""
    s3 = Bucket()
    with Simulator(s3=s3, in_progress=0):
        t = client()
        with story.when("one job names a key and one does not"):
            for more in ({"KMSKeyId": "alias/mine"}, {}):
                t.start_document_text_detection(DocumentLocation=LOC, OutputConfig={"S3Bucket": "out", "S3Prefix": "a"}, **more)
        with story.then("the files of the first use that key"):
            how = [(p["ServerSideEncryption"], p.get("SSEKMSKeyId")) for k, p in s3.puts.items() if k.endswith("/1")]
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
        with story.then("a longer failure reaches the code"):
            sim.fail_next(times=4)
            with pytest.raises(t.exceptions.ProvisionedThroughputExceededException):
                t.detect_document_text(Document={"Bytes": DOCX})
