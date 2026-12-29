"""What S3, SNS and STS answer in these tests, as mockkit stubs: the facts of a Given step.

The simulator answers Textract itself, so mockkit's own AWS stubs are off (`mockkit_aws = false` in pyproject.toml; they
would take the Textract calls too). S3, SNS and STS are real boto3 clients that talk to mockkit's HTTP server: the fixture
`aws_by_http` in conftest.py gives them its address. A call that no stub answers, and a stub that no call needs, fail the
test."""
import base64

from mockkit.story import Fact

NO_KEY = "<Error><Code>NoSuchKey</Code><Message>The specified key does not exist.</Message></Error>"
PUBLISHED = ('<PublishResponse xmlns="http://sns.amazonaws.com/doc/2010-03-31/"><PublishResult><MessageId>m-1</MessageId>'
             "</PublishResult></PublishResponse>")
NO_TOPIC = ('<ErrorResponse xmlns="http://sns.amazonaws.com/doc/2010-03-31/"><Error><Type>Sender</Type><Code>NotFound</Code>'
            "<Message>Topic does not exist</Message></Error></ErrorResponse>")


def in_s3(text: str, key: str, data: bytes, version: str = "", **more) -> Fact:
    """An object in the bucket `bkt`. With a version, only a request for that version gets it; without, only a request
    that names none."""
    wanted = version or {"$exists": False}
    return Fact(text, {"http": [{"method": "GET", "path": f"/bkt/{key}", "match": {"query": {"versionId": wanted}},
                                 "body_b64": base64.b64encode(data).decode(), **more}]})


def not_in_s3(text: str, key: str, **more) -> Fact:
    return Fact(text, {"http": [{"method": "GET", "path": f"/bkt/{key}", "status": 404, "text": NO_KEY, **more}]})


def s3_is_unreachable(text: str) -> Fact:
    return Fact(text, {"http": [{"method": "GET", "path": "/bkt/{key}", "fault": "connection_reset"}]})


def takes_files(text: str, bucket: str, folder: str) -> Fact:
    """A bucket that takes the result files of a job."""
    return Fact(text, {"http": [{"method": "PUT", "path": f"/{bucket}/{folder}/{{job}}/{{file}}", "headers": {"ETag": '"1"'}}]})


def topic(text: str, name: str, exists: bool = True) -> Fact:
    answer = {"text": PUBLISHED} if exists else {"status": 404, "text": NO_TOPIC}
    return Fact(text, {"http": [{"method": "POST", "path": "/", "match": {"body_contains": f"%3A{name}&"}, **answer}]})
