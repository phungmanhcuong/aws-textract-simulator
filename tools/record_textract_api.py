"""Record what real Textract answers for the API shapes the boto3 hook must reproduce (ap-southeast-1).
Writes api_real.json: per case, the error (code, message, status) or the top-level shape of the answer.
Resources: one S3 bucket simtest-tx-<run> with one object, deleted at the end."""
import json
import pathlib
import sys
import time
import uuid

import boto3
import botocore

REGION = "ap-southeast-1"
tx = boto3.client("textract", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
# the bucket's owner: the calls below fail if a bucket of this name belongs to someone else
account = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
root = pathlib.Path(sys.argv[1])
out = {}
pdf = (root / "tests/fixtures/pdf/mixed.pdf").read_bytes()
docx = (root / "examples/invoice.docx").read_bytes()
bucket = f"simtest-tx-{uuid.uuid4().hex[:10]}"
def run(name, fn):
    try:
        r = fn()
        r.pop("ResponseMetadata", None)
        out[name] = {"ok": True, "keys": sorted(r), "JobStatus": r.get("JobStatus"), "blocks": len(r.get("Blocks", [])),
                     "next": "NextToken" in r, "meta": r.get("DocumentMetadata"), "first_block_keys": sorted(r["Blocks"][0]) if r.get("Blocks") else None,
                     "has_page_field": any("Page" in b for b in r.get("Blocks", [])), "warnings": r.get("Warnings"), "model": r.get("AnalyzeDocumentModelVersion") or r.get("DetectDocumentTextModelVersion"), "JobId": "JobId" in r}
        return r
    except botocore.exceptions.ClientError as e:
        out[name] = {"ok": False, "code": e.response["Error"]["Code"], "message": e.response["Error"].get("Message"),
                     "status": e.response["ResponseMetadata"]["HTTPStatusCode"]}
    except botocore.exceptions.ParamValidationError as e:
        out[name] = {"ok": False, "code": "ParamValidationError", "message": str(e)[:200]}
try:
    s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.put_object(Bucket=bucket, Key="mixed.pdf", Body=pdf, ExpectedBucketOwner=account)
    run("analyze_docx_bytes", lambda: tx.analyze_document(Document={"Bytes": docx}, FeatureTypes=["TABLES"]))
    run("analyze_garbage_bytes", lambda: tx.analyze_document(Document={"Bytes": b"not a document at all"}, FeatureTypes=["TABLES"]))
    run("analyze_empty_features", lambda: tx.analyze_document(Document={"Bytes": pdf}, FeatureTypes=[]))
    run("analyze_queries_without_config", lambda: tx.analyze_document(Document={"Bytes": pdf}, FeatureTypes=["QUERIES"]))
    run("analyze_bad_feature", lambda: tx.analyze_document(Document={"Bytes": pdf}, FeatureTypes=["NOPE"]))
    run("analyze_missing_s3_object", lambda: tx.analyze_document(Document={"S3Object": {"Bucket": bucket, "Name": "missing.pdf"}}, FeatureTypes=["TABLES"]))
    run("analyze_pdf_sync_s3", lambda: tx.analyze_document(Document={"S3Object": {"Bucket": bucket, "Name": "mixed.pdf"}}, FeatureTypes=["TABLES", "LAYOUT"]))
    run("detect_pdf_sync", lambda: tx.detect_document_text(Document={"Bytes": pdf}))
    run("get_bad_job_id", lambda: tx.get_document_analysis(JobId="0" * 64))
    run("get_bad_job_id_text", lambda: tx.get_document_text_detection(JobId="0" * 64))
    run("start_missing_object", lambda: tx.start_document_analysis(DocumentLocation={"S3Object": {"Bucket": bucket, "Name": "missing.pdf"}}, FeatureTypes=["TABLES"]))
    run("start_bytes_not_allowed", lambda: tx.start_document_analysis(DocumentLocation={"Bytes": pdf}, FeatureTypes=["TABLES"]))
    job = run("start_ok", lambda: tx.start_document_analysis(DocumentLocation={"S3Object": {"Bucket": bucket, "Name": "mixed.pdf"}}, FeatureTypes=["TABLES", "LAYOUT"], ClientRequestToken="simtest-token-1"))
    again = run("start_same_token", lambda: tx.start_document_analysis(DocumentLocation={"S3Object": {"Bucket": bucket, "Name": "mixed.pdf"}}, FeatureTypes=["TABLES", "LAYOUT"], ClientRequestToken="simtest-token-1"))
    out["same_token_same_job"] = bool(job and again and job["JobId"] == again["JobId"])
    run("get_in_progress", lambda: tx.get_document_analysis(JobId=job["JobId"]))
    for _ in range(60):
        r = tx.get_document_analysis(JobId=job["JobId"])
        if r["JobStatus"] != "IN_PROGRESS":
            break
        time.sleep(3)
    run("get_done", lambda: tx.get_document_analysis(JobId=job["JobId"]))
    first = run("get_page_maxresults_2", lambda: tx.get_document_analysis(JobId=job["JobId"], MaxResults=2))
    if first and first.get("NextToken"):
        run("get_next_page", lambda: tx.get_document_analysis(JobId=job["JobId"], MaxResults=2, NextToken=first["NextToken"]))
    run("get_maxresults_0", lambda: tx.get_document_analysis(JobId=job["JobId"], MaxResults=0))
    run("get_bad_next_token", lambda: tx.get_document_analysis(JobId=job["JobId"], NextToken="bogus"))
    run("get_analysis_with_text_api", lambda: tx.get_document_text_detection(JobId=job["JobId"]))
finally:
    for o in s3.list_objects_v2(Bucket=bucket, ExpectedBucketOwner=account).get("Contents", []):
        s3.delete_object(Bucket=bucket, Key=o["Key"], ExpectedBucketOwner=account)
    s3.delete_bucket(Bucket=bucket, ExpectedBucketOwner=account)
p = pathlib.Path(__file__).resolve().parent.parent / "tests/fixtures/api/real_textract_api.json"
p.write_text(json.dumps(out, indent=1, default=str))
print("cases", len(out), "->", p)
