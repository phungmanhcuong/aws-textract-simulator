"""SIGNATURES on the contracts of signed.py, and the full form of query answers in a job of two pages.
`expect` was written before the first recording (2026-12-28)."""
from .documents import DOCUMENTS
from .signed import SIGNED

DOCUMENTS.update({f"signed_{n}": (lambda make=make: make()[0]) for n, make in SIGNED.items()})
CASES = [{"name": f"signed_{n}", "op": "analyze_document", "expect": "ok", "keep": "full",
          "params": {"Document": {"Bytes": "${doc:signed_%s}" % n}, "FeatureTypes": ["SIGNATURES"]}} for n in SIGNED]
Q = [{"Text": "What is the order number?", "Alias": "ORDER", "Pages": ["*"]}, {"Text": "Who is the customer?"},
     {"Text": "What is the bank account?", "Pages": ["2"]}]
CASES += [
    {"name": "queries_two_pages", "op": "start_document_analysis", "expect": "ok", "pages": 2, "params": {
        "DocumentLocation": {"S3Object": {"Bucket": "${bucket}", "Name": "${s3:two}"}}, "FeatureTypes": ["QUERIES", "SIGNATURES"],
        "QueriesConfig": {"Queries": Q}}},
    {"name": "queries_two_pages_result", "op": "get_document_analysis", "expect": "ok", "wait": True, "keep": "full",
     "params": {"JobId": "${job:queries_two_pages}"}},
    {"name": "queries_all_features", "op": "analyze_document", "expect": "ok", "keep": "full", "params": {
        "Document": {"Bytes": "${doc:one}"}, "FeatureTypes": ["TABLES", "FORMS", "LAYOUT", "QUERIES", "SIGNATURES"],
        "QueriesConfig": {"Queries": Q[:2]}}},
    {"name": "queries_30_job", "op": "start_document_analysis", "expect": "ok", "params": {
        "DocumentLocation": {"S3Object": {"Bucket": "${bucket}", "Name": "${s3:one}"}}, "FeatureTypes": ["QUERIES"],
        "QueriesConfig": {"Queries": [{"Text": f"What is the price of item {i}?"} for i in range(30)]}}},
    {"name": "queries_31_job", "op": "start_document_analysis", "expect": "InvalidParameterException", "params": {
        "DocumentLocation": {"S3Object": {"Bucket": "${bucket}", "Name": "${s3:one}"}}, "FeatureTypes": ["QUERIES"],
        "QueriesConfig": {"Queries": [{"Text": f"What is the price of item {i}?"} for i in range(31)]}}},
    {"name": "queries_pages_out_of_range_job", "op": "start_document_analysis", "expect": "ok", "params": {
        "DocumentLocation": {"S3Object": {"Bucket": "${bucket}", "Name": "${s3:one}"}}, "FeatureTypes": ["QUERIES"],
        "QueriesConfig": {"Queries": [{"Text": "What is the order number?", "Pages": ["7"]}]}}},
    {"name": "queries_pages_out_of_range_result", "op": "get_document_analysis", "expect": "ok", "wait": True, "keep": "full",
     "params": {"JobId": "${job:queries_pages_out_of_range_job}"}},
]
