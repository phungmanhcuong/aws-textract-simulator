#!/usr/bin/env python3
"""Ask real Textract the questions: python benchmarks/questions/record.py   (billed: one QUERIES page per document)"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO)]
import boto3  # noqa: E402
from questions import ROUNDS, SETS  # noqa: E402

from tools.recorder.run import price, spend  # noqa: E402

client = boto3.client("textract", region_name="us-east-1")
for docs in SETS.values():
    for doc, asked in docs.items():
        out = HERE / "real" / f"{doc.split('/')[1]}.json"
        if out.exists():
            continue
        params = {"FeatureTypes": ["QUERIES"], "QueriesConfig": {"Queries": [{"Text": q} for q in asked]}}
        spend(price("analyze_document", params, 1), f"questions {doc}")
        r = client.analyze_document(Document={"Bytes": (REPO / ROUNDS / doc.split("/")[0] / "pdf" / f"{doc.split('/')[1]}.pdf").read_bytes()}, **params)
        r.pop("ResponseMetadata")
        r["Blocks"] = [b for b in r["Blocks"] if b["BlockType"] in ("QUERY", "QUERY_RESULT", "PAGE")]
        r["Blocks"][0].pop("Relationships")
        out.write_text(json.dumps(r, separators=(",", ":")) + "\n")
print("done")
