#!/usr/bin/env python3
"""Read every scan of a set with real Textract: python benchmarks/scans/record.py dev
One billed AnalyzeDocument call per scan (LAYOUT + TABLES, with FORMS for documents with form fields), kept in
real/<set>/<document>.<quality>.json.gz. Scans already recorded are skipped; tools/recorder's cost limit applies."""
import concurrent.futures as cf
import gzip
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO)]
import boto3  # noqa: E402
from botocore.config import Config  # noqa: E402
from qualities import QUALITIES, scan  # noqa: E402
from sets import ROUNDS, SEED, SETS  # noqa: E402

from tools.recorder.run import price, spend  # noqa: E402

RENDER = threading.Lock()         # PDFium is not made for threads


def one(client, which, doc, forms, quality):
    name = doc.split("/")[1]
    out = HERE / "real" / which / f"{name}.{quality}.json.gz"
    if out.exists():
        return
    rd = REPO / ROUNDS / doc.split("/")[0] / "pdf" / f"{name}.pdf"
    params = {"FeatureTypes": ["LAYOUT", "TABLES"] + (["FORMS"] if forms else [])}
    with RENDER:
        data = scan(rd.read_bytes(), 0, quality, SEED[which])
    spend(price("analyze_document", params, 1), f"scan {which} {name} {quality}")
    for wait in (1, 2, 4, 8, 15, 30, 30):
        try:
            r = client.analyze_document(Document={"Bytes": data}, **params)
            break
        except client.exceptions.ClientError as e:
            if "hroughput" not in str(e) and "hrottl" not in str(e):
                print("FAIL", name, quality, str(e)[:150])
                return
            time.sleep(wait)
    r.pop("ResponseMetadata", None)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(json.dumps(r, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    which = sys.argv[1]
    client = boto3.client("textract", region_name="us-east-1", config=Config(retries={"max_attempts": 1}, max_pool_connections=8))
    jobs = [(d, f, q) for d, f in SETS[which].items() for q in QUALITIES]
    with cf.ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda j: one(client, which, *j), jobs))
    print(len(list((HERE / "real" / which).glob("*.gz"))), "of", len(jobs), "recorded")
