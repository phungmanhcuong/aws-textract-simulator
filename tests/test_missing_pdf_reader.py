"""PDF support is an optional extra. What a user sees who did not install it.

Written as stories (mockkit): Given / When / Then."""
import sys
from pathlib import Path

import pytest

boto3 = pytest.importorskip("boto3")
from aws_facts import in_s3  # noqa: E402
from mockkit.story import feature  # noqa: E402

from textract_simulator import Simulator  # noqa: E402

pytestmark = feature("A missing PDF reader")
PDF = (Path(__file__).parent / "fixtures/docx/pdf/invoice.pdf").read_bytes()

DOCUMENT = {"detect_document_text": {"Document": {"Bytes": PDF}},
            "start_document_text_detection": {"DocumentLocation": {"S3Object": {"Bucket": "bkt", "Name": "invoice.pdf"}}}}


@pytest.mark.parametrize("operation", ["detect_document_text", "start_document_text_detection"], ids=["at-once", "as-a-job"])
def test_a_pdf_without_pdfplumber(story, monkeypatch, aws_by_http, operation):
    """The error names what to install; it does not blame the document."""
    story.given(in_s3("a valid PDF in S3", "invoice.pdf", PDF) if operation.startswith("start") else "a valid PDF")
    story.given("a machine without pdfplumber")
    monkeypatch.setitem(sys.modules, "pdfplumber", None)
    with Simulator():
        client = boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")
        with story.when(f"{operation} reads it") as answer:
            getattr(client, operation)(**DOCUMENT[operation])
    with story.then("it is an ImportError that names the extra"):
        assert answer.raised(ImportError, match=r"aws-textract-simulator\[pdf\]")
