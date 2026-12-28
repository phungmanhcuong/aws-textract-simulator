#!/usr/bin/env python3
"""Ask real Textract and the simulator the same questions.

    python tools/recorder/run.py real  FAMILY [--only TEXT] [--again]   record (billed; us-east-1)
    python tools/recorder/run.py sim   FAMILY                           compare the simulator with the recording
    python tools/recorder/run.py spent                                  what the recordings cost so far, at most

A family is a module cases_FAMILY.py next to this file: CASES, a list of dicts
    name    unique
    op      boto3 method, e.g. "analyze_document"
    params  its arguments. "${doc:NAME}" is the bytes of documents.py's NAME, "${s3:NAME}" the key of that document in
            the bucket, "${bucket}" the bucket, "${job:CASE}", "${next:CASE}" the JobId / NextToken CASE returned,
            "${out:CASE.Field}" any top-level field it returned
    expect  what I expected before the first run: "ok" or an error code
    after   cases to run first, in this thread
    wait    repeat until JobStatus / Status is no longer IN_PROGRESS
    keep    "full": keep the whole answer in recorded/FAMILY/NAME.json; else only what identifies it
    pages   billed pages (default 1)

The recording is tests/fixtures/api/recorded/FAMILY.json. Account number, bucket, job and request ids are replaced
before anything is written. Real calls stop when the worst-case cost of all of them would pass LIMIT dollars.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import importlib
import json
import re
import sys
import threading
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tools.recorder.documents import document  # noqa: E402

REGION = "us-east-1"
LIMIT = 20.0
RECORDED = REPO / "tests/fixtures/api/recorded"
LEDGER = REPO / ".textract-cost.json"            # not in git
FEATURE = {"TABLES": 0.015, "FORMS": 0.05, "QUERIES": 0.015, "SIGNATURES": 0.0035, "LAYOUT": 0.004}
THROTTLED = {"ProvisionedThroughputExceededException", "ThrottlingException", "LimitExceededException"}
_lock = threading.Lock()


def price(op: str, params: dict, pages: int) -> float:
    """The most this call can cost, in US dollars (aws.amazon.com/textract/pricing, read 2026-12-28)."""
    if op in ("analyze_document", "start_document_analysis"):
        each = sum(FEATURE.get(f, 0) for f in params.get("FeatureTypes") or ()) + (0.01 if params.get("AdaptersConfig") else 0)
    else:
        each = {"detect_document_text": 0.0015, "start_document_text_detection": 0.0015, "analyze_expense": 0.01,
                "start_expense_analysis": 0.01, "analyze_id": 0.025, "start_lending_analysis": 0.07,
                "start_document_insights": 0.06}.get(op, 0.0)
    return each * pages


def spend(amount: float, note: str):
    """Book the cost before the call; refuse it if the total would pass the limit."""
    with _lock:
        book = json.loads(LEDGER.read_text()) if LEDGER.exists() else {"total": 0.0, "calls": {}}
        if book["total"] + amount > LIMIT:
            raise SystemExit(f"stopped: {note} would bring the cost to ${book['total'] + amount:.2f} (limit ${LIMIT})")
        book["total"] = round(book["total"] + amount, 6)
        book["calls"][note] = round(book["calls"].get(note, 0) + amount, 6)
        LEDGER.write_text(json.dumps(book, indent=1))


def documents_in(value) -> set:
    if isinstance(value, dict):
        return set().union(*map(documents_in, value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*map(documents_in, value)) if value else set()
    return set(re.findall(r"\$\{(?:s3|doc):([^}]+)\}", value)) if isinstance(value, str) else set()


def fill(value, ctx):
    if isinstance(value, dict):
        return {k: fill(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, ctx) for v in value]
    if not isinstance(value, str):
        return value
    if value.startswith("${doc:"):
        return document(value[6:-1])
    return re.sub(r"\$\{([^}]+)\}", lambda m: f"docs/{m[1][3:]}" if m[1].startswith("s3:") else str(ctx.get(m[1], "0" * 64)),
                  value)


def shape(answer: dict) -> dict:
    """What identifies an answer without its content."""
    out = {"ok": True, "keys": sorted(answer), "status": answer.get("JobStatus") or answer.get("Status"),
           "message": answer.get("StatusMessage") or answer.get("ErrorMessage"), "next": "NextToken" in answer,
           "meta": answer.get("DocumentMetadata"), "warnings": answer.get("Warnings")}
    if "Blocks" in answer:
        kinds: dict = {}
        for b in answer["Blocks"]:
            kinds[b["BlockType"]] = kinds.get(b["BlockType"], 0) + 1
        out["blocks"] = kinds
    return {k: v for k, v in out.items() if v not in (None, False)}


def ask(client, case: dict, ctx: dict, real: bool) -> tuple:
    import botocore.exceptions as ex
    params = fill(case.get("params") or {}, ctx)
    if real and price(case["op"], params, 1):
        spend(price(case["op"], params, case.get("pages", 1)), case["name"])
    pause = 1.0
    for _ in range(400):
        try:
            r = getattr(client, case["op"])(**params)
            r.pop("ResponseMetadata", None)
            if case.get("wait") and (r.get("JobStatus") or r.get("Status")) in ("IN_PROGRESS", "CREATED", "CREATION_IN_PROGRESS"):
                time.sleep(2 if real else 0)
                continue
            for k, v in r.items():
                if isinstance(v, (str, int)):
                    ctx[f"out:{case['name']}.{k}"] = v
            ctx[f"job:{case['name']}"] = r.get("JobId") or r.get("JobArn") or "0" * 64
            if "NextToken" in r:
                ctx[f"next:{case['name']}"] = r["NextToken"]
            return shape(r), r
        except ex.ClientError as e:
            err = e.response["Error"]
            if real and err["Code"] in THROTTLED:
                time.sleep(pause)
                pause = min(pause * 1.6, 15)
                continue
            return {"ok": False, "code": err["Code"], "message": err.get("Message"),
                    "status": e.response["ResponseMetadata"]["HTTPStatusCode"]}, None
        except ex.ParamValidationError as e:
            return {"ok": False, "code": "ParamValidationError", "message": str(e)[:300]}, None
        except Exception as e:  # noqa: BLE001  (a simulator that raises is a result)
            return {"ok": False, "code": "crash:" + type(e).__name__, "message": str(e)[:300]}, None
    return {"ok": False, "code": "gave up"}, None


def chains(cases: list) -> list:
    """Cases that depend on each other, in order; independent chains run side by side."""
    by, parent = {c["name"]: c for c in cases}, {}

    def root(n):
        while parent.get(n, n) != n:
            n = parent[n]
        return n
    for c in cases:
        needs = set(c.get("after") or ()) | set(re.findall(r"\$\{(?:job|next|out):([^}.]+)", json.dumps(c.get("params") or {})))
        for n in needs & set(by):
            parent[root(c["name"])] = root(n)
    groups: dict = {}
    for c in cases:
        groups.setdefault(root(c["name"]), []).append(c)
    return list(groups.values())


def scrub(text: str, bucket: str, account: str) -> str:
    text = text.replace(bucket, "simtest-bucket").replace(account, "123456789012")
    return re.sub(r"\b[0-9a-f]{64}\b", "0" * 64, text)


def record(family: str, only: str, again: bool):
    import boto3
    from botocore.config import Config
    module = importlib.import_module(f"tools.recorder.cases_{family}")
    store = RECORDED / f"{family}.json"
    known = json.loads(store.read_text()) if store.exists() else {}
    want = [g for g in chains(module.CASES)
            if any((again or c["name"] not in known) and only in c["name"] for c in g)]
    if not want:
        return print("nothing to record")
    cfg = Config(retries={"mode": "standard", "max_attempts": 1}, read_timeout=120)
    account = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
    s3, tx = boto3.client("s3", region_name=REGION), boto3.client("textract", region_name=REGION, config=cfg)
    bucket = f"simtest-tx-{uuid.uuid4().hex[:10]}"
    ctx = {"bucket": bucket, "account": account, "run": bucket[-10:]}
    owner = {"ExpectedBucketOwner": account}
    s3.create_bucket(Bucket=bucket)
    try:
        names = set().union(*(documents_in(c.get("params") or {}) for g in want for c in g))
        for n in names:                     # made here, one by one: PDFium, which scans pages, is not made for threads
            document(n)
        with cf.ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda n: s3.put_object(Bucket=bucket, Key=f"docs/{n}", Body=document(n), **owner), names))

        def go(group):
            for c in group:
                got, full = ask(tx, c, ctx, True)
                if c["op"].startswith("start_") and got.get("ok") and c.get("list_output"):
                    ctx["listed"] = c["name"]
                with _lock:
                    known[c["name"]] = json.loads(scrub(json.dumps({"expected": c.get("expect", ""), **got}), bucket, account))
                    if full is not None and c.get("keep") == "full":
                        (RECORDED / family).mkdir(parents=True, exist_ok=True)
                        text = json.dumps(full, separators=(",", ":"), ensure_ascii=False, default=str)
                        (RECORDED / family / f"{c['name']}.json").write_text(scrub(text, bucket, account))
                mark = "as expected" if known[c["name"]].get("code", "ok") == c.get("expect", "ok") else "DIFFERENT"
                if mark == "DIFFERENT" or not got.get("ok"):
                    print(f"{mark:12}{c['name']:36}{scrub(json.dumps(got), bucket, account)[:230]}", flush=True)
        with cf.ThreadPoolExecutor(5) as pool:
            for f in [pool.submit(go, g) for g in want]:
                f.result()
        after = getattr(module, "after_real", None)
        if after:
            after(tx, s3, ctx, known, lambda t: scrub(t, bucket, account))
    finally:
        cleanup = getattr(module, "cleanup_real", None)
        if cleanup:
            cleanup(tx, ctx)
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, **owner):
            for obj in page.get("Contents", []):
                s3.delete_object(Bucket=bucket, Key=obj["Key"], **owner)
        s3.delete_bucket(Bucket=bucket, **owner)
        RECORDED.mkdir(parents=True, exist_ok=True)
        order = [c["name"] for c in module.CASES]
        store.write_text(json.dumps({n: known[n] for n in sorted(known, key=lambda n: order.index(n) if n in order else 999)},
                                    indent=1, ensure_ascii=False) + "\n")
    print("spent at most $%.2f" % json.loads(LEDGER.read_text())["total"] if LEDGER.exists() else "")


class MemoryS3:
    """The S3 calls the simulator makes, on a dict."""
    def __init__(self, bucket: str, names):
        self.bucket, self.files = bucket, {f"docs/{n}": document(n) for n in names}

    def get_object(self, Bucket, Key, VersionId=None):
        import io
        if Bucket != self.bucket or VersionId:
            raise KeyError(Key)
        return {"Body": io.BytesIO(self.files[Key])}

    def put_object(self, Bucket, Key, Body, **kw):
        if Bucket != self.bucket:
            raise KeyError(Bucket)
        if "none" in str(kw.get("SSEKMSKeyId")):
            raise KeyError("KMS")
        self.files[Key] = Body


class NoKeys:
    def describe_key(self, KeyId):
        raise KeyError(KeyId)


def simulate(family: str, **options) -> dict:
    """The simulator's answers to a family's cases, in the form of the recording, plus "_files": what it wrote."""
    import boto3

    from textract_simulator import Simulator
    cases = importlib.import_module(f"tools.recorder.cases_{family}").CASES
    bucket = "simtest-bucket"
    s3 = MemoryS3(bucket, set().union(*(documents_in(c.get("params") or {}) for c in cases)))
    ctx, out = {"bucket": bucket, "account": "123456789012", "run": "0123456789"}, {}
    with Simulator(strict=True, s3=s3, kms=NoKeys(), **options):
        client = boto3.client("textract", region_name=REGION, aws_access_key_id="t", aws_secret_access_key="t")
        for group in chains(cases):
            for c in group:
                got, full = ask(client, c, ctx, False)
                out[c["name"]] = json.loads(scrub(json.dumps(got), bucket, ctx["account"]))
                if full is not None:
                    out[c["name"]]["full"] = full
    out["_files"] = {scrub(k, bucket, ctx["account"]): v for k, v in s3.files.items() if not k.startswith("docs/")}
    return out


def differs(real: dict, got: dict, counts: bool = False) -> list:
    """The parts of an answer that are not the same: code and message of an error; fields, status and pages of a
    result (and how many blocks of each type it has, if asked)."""
    keys = ("ok", "keys", "status", "message", "next", "meta", "warnings") + (("blocks",) if counts else ()) if real.get("ok") \
        else ("ok", "code", "message", "status")
    return [k for k in keys if real.get(k) != got.get(k)]


def compare(family: str, counts: bool = False) -> dict:
    """{case: (parts that differ, real, simulated)} for the recorded cases that do not agree."""
    real = json.loads((RECORDED / f"{family}.json").read_text())
    got = simulate(family)
    return {n: (d, r, got.get(n, {})) for n, r in real.items() if not n.startswith("_") and (d := differs(r, got.get(n, {}), counts))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("real", "sim", "spent"))
    ap.add_argument("family", nargs="?")
    ap.add_argument("--only", default="")
    ap.add_argument("--again", action="store_true")
    a = ap.parse_args()
    if a.what == "spent":
        print(LEDGER.read_text() if LEDGER.exists() else "nothing")
    elif a.what == "real":
        record(a.family, a.only, a.again)
    else:
        bad = compare(a.family, counts=True)
        for name, (parts, real, got) in bad.items():
            print(name, parts, "\n   real", json.dumps(real)[:330], "\n   sim ", json.dumps({k: v for k, v in got.items() if k != "full"})[:330])
        print(len(bad), "differ")
