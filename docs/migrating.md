# Migrating from stubs, recorded JSON or moto

| Before | aws-textract-simulator |
|---|---|
| `botocore.stub.Stubber` with a hand-written response | `with Simulator():` answers from the document itself |
| a JSON file recorded from real Textract per test document | the response is computed from the document: new test documents need no recording |
| moto's Textract mock (fixed, mostly empty responses) | blocks for the document's actual text, tables and forms |
| LocalStack | Textract is not in LocalStack's community image |

Keep a real recording where an exact real answer matters (OCR of a scan, a model-specific detail). For the shape and
the logic around it, the simulator is enough.

```python
import boto3
from textract_simulator import Simulator

with Simulator():
    out = boto3.client("textract", region_name="us-east-1").detect_document_text(
        Document={"Bytes": open("examples/invoice.docx", "rb").read()})
    assert out["DocumentMetadata"]["Pages"] == 1
```
