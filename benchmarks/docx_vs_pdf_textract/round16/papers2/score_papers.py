#!/usr/bin/env python3
"""AnalyzeExpense and AnalyzeID on twelve unseen papers (the second set), against what is printed on them.

    python benchmarks/docx_vs_pdf_textract/round16/papers2/score_papers.py real     # ask real Textract (billed)
    python benchmarks/docx_vs_pdf_textract/round16/papers2/score_papers.py [-v]     # score both

The rules were written before any answer was seen. A field is right when a field of that type has the printed text
(spaces, case and closing punctuation aside). An address may have the party's name before it, as Textract returns it. TOTAL and
AMOUNT_DUE stand for each other when both are printed with the same amount. Line items are matched in order."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))
NAMES = sorted(p.stem for p in (HERE / "truth").glob("*.json"))


def key(text: str) -> str:
    return re.sub(r"\s+", "", text).lower().strip(".,;:")


def ask(client, name: str) -> dict:
    data, kind = (HERE / "pdf" / f"{name}.pdf").read_bytes(), json.loads((HERE / "truth" / f"{name}.json").read_text())["kind"]
    got = client.analyze_expense(Document={"Bytes": data}) if kind == "expense" else client.analyze_id(DocumentPages=[{"Bytes": data}])
    return {k: v for k, v in got.items() if k != "ResponseMetadata"}


def fields(answer: dict) -> list:
    if "IdentityDocuments" in answer:
        return [(f["Type"]["Text"], f["ValueDetection"]["Text"]) for d in answer["IdentityDocuments"] for f in d["IdentityDocumentFields"]]
    return [(f["Type"]["Text"], f["ValueDetection"]["Text"]) for d in answer["ExpenseDocuments"] for f in d["SummaryFields"]]


def items(answer: dict) -> list:
    return [{f["Type"]["Text"]: f["ValueDetection"]["Text"] for f in i["LineItemExpenseFields"]} for d in answer.get("ExpenseDocuments", [])
            for g in d["LineItemGroups"] for i in g["LineItems"]]


def score(answer: dict, truth: dict) -> dict:
    want, got = truth.get("summary") or truth["fields"], fields(answer)
    wrong = []
    for name, text in want.items():
        types, right = {name}, {key(text)}
        if name in ("TOTAL", "AMOUNT_DUE") and want.get("TOTAL") == want.get("AMOUNT_DUE"):
            types = {"TOTAL", "AMOUNT_DUE"}
        if name in ("VENDOR_ADDRESS", "RECEIVER_ADDRESS"):
            right.add(key(want.get(name.replace("ADDRESS", "NAME"), "") + text))
        if not any(t in types and key(v) in right for t, v in got):
            wrong.append((name, text, [v for t, v in got if t in types]))
    said = [(t, v) for t, v in got if v and t in want]
    rows, mine = truth.get("items") or [], items(answer)
    cells = [(k, v, mine[i].get(k, "") if i < len(mine) else "") for i, r in enumerate(rows) for k, v in r.items()]
    bad = [c for c in cells if key(c[1]) != key(c[2])]
    return {"fields": len(want), "right": len(want) - len(wrong), "said": len(said), "cells": len(cells), "cells_right": len(cells) - len(bad),
            "rows": len(rows), "rows_found": len(mine), "wrong": wrong, "bad": bad}


def main():
    import boto3
    if "real" in sys.argv:
        from tools.recorder.run import spend
        client = boto3.client("textract", region_name="us-east-1")
        (HERE / "real").mkdir(exist_ok=True)
        for n in NAMES:
            out = HERE / "real" / f"{n}.json"
            if not out.exists():
                spend(0.025, f"round16b {n}")
                out.write_text(json.dumps(ask(client, n), separators=(",", ":"), ensure_ascii=False))
        return
    from textract_simulator import Simulator
    total = {w: dict.fromkeys(("fields", "right", "cells", "cells_right"), 0) for w in ("simulator", "real")}
    with Simulator():
        client = boto3.client("textract", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")
        ours = {n: ask(client, n) for n in NAMES}
    print(f"{'paper':28}{'fields right: simulator, real':34}line item cells right: simulator, real")
    for n in NAMES:
        truth = json.loads((HERE / "truth" / f"{n}.json").read_text())
        s = {"simulator": score(ours[n], truth), "real": score(json.loads((HERE / "real" / f"{n}.json").read_text()), truth)}
        for w in s:
            for k in total[w]:
                total[w][k] += s[w][k]
        a, b = s["simulator"], s["real"]
        print(f"{n:28}{a['right']:3} {b['right']:3} of {a['fields']:3}{'':17}{a['cells_right']:3} {b['cells_right']:3} of {a['cells']:3}")
        if "-v" in sys.argv:
            for w in s:
                print("     ", w, s[w]["wrong"], s[w]["bad"][:8], "rows", s[w]["rows_found"], "of", s[w]["rows"])
    print(json.dumps(total))


if __name__ == "__main__":
    main()
