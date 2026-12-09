"""record_textract_holdout.py real|sim CASES.json OUT.json : run Textract API cases on real Textract (ap-southeast-1, one simtest bucket made
and deleted here) or on aws-textract-simulator's boto3 hook, and keep for each case what the hook tests compare:
an error's code and message, or an answer's top-level keys, JobStatus and whether a NextToken came back.
record_textract_holdout.py score REAL.json SIM.json : cases that agree (throttled real answers left out).

A case: {"name", "op": "analyze_document" | "detect_document_text" | "start_document_analysis" |
"start_document_text_detection" | "get_document_analysis" | "get_document_text_detection", "params": {...},
"wait": true (a get polls until the job is no longer IN_PROGRESS)}. Placeholders in params: "${pdf}" (bytes of a
two-page PDF), "${docx}" (bytes of a .docx), "${garbage}" (bytes that are no document), "${bucket}", "${pdf_key}" (the
PDF in the bucket), "${missing_key}", "${job:NAME}" (JobId from case NAME), "${next:NAME}" (NextToken from case NAME).
"""
import io
import json
import pathlib
import sys
import time
import uuid

import boto3
import botocore

REGION = "ap-southeast-1"
REPO = pathlib.Path(__file__).resolve().parents[1]
PDF = (REPO / "tests/fixtures/pdf/mixed.pdf").read_bytes()
TWO = (REPO / "tests/fixtures/docx/documents/meeting_minutes.docx").read_bytes()
DOCX = (REPO / "examples/invoice.docx").read_bytes()
OPS = {"analyze_document", "detect_document_text", "start_document_analysis", "start_document_text_detection",
       "get_document_analysis", "get_document_text_detection"}


class FakeS3:
    def get_object(self, Bucket, Key, **kw):
        if Key != "mixed.pdf":
            raise KeyError(Key)
        return {"Body": io.BytesIO(TWO)}


def fill(value, ctx):
    if isinstance(value, dict):
        return {k: fill(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, ctx) for v in value]
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        key = value[2:-1]
        if key in ctx:
            return ctx[key]
        kind, _, name = key.partition(":")
        return ctx.get(f"{kind}:{name}", "0" * 64)
    return value


def run(target: str, cases: list) -> dict:
    out, sim = {}, None
    tx = boto3.client("textract", region_name=REGION if target == "real" else "us-east-1",
                      **({} if target == "real" else {"aws_access_key_id": "t", "aws_secret_access_key": "t"}))
    bucket = f"simtest-tx-{uuid.uuid4().hex[:10]}"
    ctx = {"pdf": PDF, "docx": DOCX, "garbage": b"not a document at all", "bucket": bucket, "pdf_key": "mixed.pdf",
           "missing_key": "missing.pdf"}
    s3 = boto3.client("s3", region_name=REGION)
    account = None      # the bucket's owner: later calls fail if a bucket of this name belongs to someone else
    if target == "real":
        account = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
        s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": REGION})
        s3.put_object(Bucket=bucket, Key="mixed.pdf", Body=PDF, ExpectedBucketOwner=account)
    else:
        sys.path.insert(0, str(REPO))
        from textract_simulator import Simulator
        sim = Simulator(s3=FakeS3()).start()    # answers every Textract client, also the one made above
    try:
        for case in cases:
            if case.get("op") not in OPS:
                out[case["name"]] = {"skipped": f"op {case.get('op')!r} not allowed"}
                continue
            params = fill(case.get("params") or {}, ctx)
            for _ in range(60 if case.get("wait") else 1):
                try:
                    r = getattr(tx, case["op"])(**params)
                    r.pop("ResponseMetadata", None)
                    if case.get("wait") and r.get("JobStatus") == "IN_PROGRESS":
                        time.sleep(2 if target == "real" else 0)
                        continue
                    out[case["name"]] = {"ok": True, "keys": sorted(r), "JobStatus": r.get("JobStatus"),
                                         "next": "NextToken" in r}
                    if "JobId" in r:
                        ctx[f"job:{case['name']}"] = r["JobId"]
                    if "NextToken" in r:
                        ctx[f"next:{case['name']}"] = r["NextToken"]
                except botocore.exceptions.ClientError as e:
                    out[case["name"]] = {"ok": False, "code": e.response["Error"]["Code"],
                                         "message": e.response["Error"].get("Message")}
                except botocore.exceptions.ParamValidationError as e:
                    out[case["name"]] = {"ok": False, "code": "ParamValidationError", "message": str(e)[:300]}
                except Exception as e:  # noqa: BLE001  (a simulator that raises is a result)
                    out[case["name"]] = {"ok": False, "code": "crash:" + type(e).__name__, "message": str(e)[:300]}
                break
            print(target, case["name"], json.dumps(out[case["name"]])[:160], flush=True)
    finally:
        if target == "real":
            for obj in s3.list_objects_v2(Bucket=bucket, ExpectedBucketOwner=account).get("Contents", []):
                s3.delete_object(Bucket=bucket, Key=obj["Key"], ExpectedBucketOwner=account)
            s3.delete_bucket(Bucket=bucket, ExpectedBucketOwner=account)
        elif sim is not None:
            sim.stop()
    return out


def same(real: dict, got: dict) -> bool:
    keys = ("ok", "code", "message") if not real.get("ok") else ("ok", "keys", "JobStatus", "next")
    return {k: real.get(k) for k in keys} == {k: got.get(k) for k in keys}


if __name__ == "__main__":
    if sys.argv[1] == "score":
        real, sim = (json.loads(pathlib.Path(p).read_text()) for p in sys.argv[2:4])
        names = [n for n, r in real.items() if "skipped" not in r and r.get("code") != "ProvisionedThroughputExceededException"]
        bad = [n for n in names if not same(real[n], sim.get(n, {}))]
        print(f"cases agree {len(names) - len(bad)}/{len(names)}  (throttled left out: "
              f"{sum(1 for r in real.values() if r.get('code') == 'ProvisionedThroughputExceededException')})")
        for n in bad:
            print(" ", n, "\n    real", json.dumps(real[n])[:300], "\n    sim ", json.dumps(sim.get(n))[:300])
    else:
        result = run(sys.argv[1], json.loads(pathlib.Path(sys.argv[2]).read_text()))
        pathlib.Path(sys.argv[3]).write_text(json.dumps(result, indent=1))
