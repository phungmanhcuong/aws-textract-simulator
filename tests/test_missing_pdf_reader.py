"""PDF support is an optional extra. What a user sees who did not install it.

Written as stories (mockkit): Given / When / Then."""
import sys
from pathlib import Path

import pytest

boto3 = pytest.importorskip("boto3")
from mockkit.story import feature  # noqa: E402

from textract_simulator import Simulator  # noqa: E402

pytestmark = feature("A missing PDF reader")
PDF = (Path(__file__).parent / "fixtures/docx/pdf/invoice.pdf").read_bytes()


class Bucket:
    def get_object(self, **kw):
        import io
        return {"Body": io.BytesIO(PDF)}


@pytest.mark.parametrize("operation, document", [
    ("detect_document_text", {"Document": {"Bytes": PDF}}),
    ("start_document_text_detection", {"DocumentLocation": {"S3Object": {"Bucket": "bkt", "Name": "invoice.pdf"}}}),
], ids=["at-once", "as-a-job"])
def test_a_pdf_without_pdfplumber(story, monkeypatch, operation, document):
    """The error names what to install; it does not blame the document."""
    story.given("a valid PDF, on a machine without pdfplumber")
    monkeypatch.setitem(sys.modules, "pdfplumber", None)
    with Simulator(s3=Bucket()):
        client = boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")
        with story.when(f"{operation} reads it") as answer:
            getattr(client, operation)(**document)
    with story.then("it is an ImportError that names the extra"):
        assert answer.raised(ImportError, match=r"aws-textract-simulator\[pdf\]")
