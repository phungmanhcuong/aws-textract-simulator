"""pytest fixtures, registered through the `pytest11` entry point when aws-textract-simulator is installed.

    def test_invoice(textract_client, textract_simulator):
        out = textract_client.analyze_document(Document={"Bytes": open("invoice.docx", "rb").read()},
                                               FeatureTypes=["TABLES"])
        assert textract_simulator.calls[0][0] == "AnalyzeDocument"

`textract_simulator` is a started Simulator, stopped after the test. `textract_client` is a boto3 Textract client in us-east-1 with
dummy credentials, answered by that simulator. AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION and AWS_REGION are set to
dummy values for the test (AWS_PROFILE, AWS_DEFAULT_PROFILE, AWS_SESSION_TOKEN, AWS_ENDPOINT_URL removed), so code that
makes its own client does not look for real credentials.
"""
import pytest


@pytest.fixture()
def textract_simulator(monkeypatch):
    from .hook import Simulator
    for name, value in (("AWS_ACCESS_KEY_ID", "testing"), ("AWS_SECRET_ACCESS_KEY", "testing"),
                        ("AWS_DEFAULT_REGION", "us-east-1"), ("AWS_REGION", "us-east-1")):   # AWS_REGION wins if set
        monkeypatch.setenv(name, value)
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    with Simulator() as sim:
        yield sim


@pytest.fixture()
def textract_client(textract_simulator):
    import boto3
    return boto3.client("textract", region_name="us-east-1", aws_access_key_id="testing", aws_secret_access_key="testing")
