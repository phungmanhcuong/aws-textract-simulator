#!/usr/bin/env python3
"""Answers against the known ones: python benchmarks/questions/score_questions.py dev|unseen [-v]"""
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO)]
from questions import ROUNDS, SETS  # noqa: E402


def key(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", "", text).rstrip(".").lower()         # a missing space is a matter of reading, not of answering


def answers(blocks: list) -> dict:
    by_id = {b["Id"]: b for b in blocks}
    return {b["Query"]["Text"]: " ".join(by_id[i]["Text"] for r in b.get("Relationships") or [] if r["Type"] == "ANSWER" for i in r["Ids"])
            for b in blocks if b["BlockType"] == "QUERY"}


def score(which: str, verbose: bool = False) -> dict:
    from textract_simulator import analyze_document
    total = {"real": 0, "sim": 0, "asked": 0}
    for doc, asked in SETS[which].items():
        rd, name = doc.split("/")
        real = answers(json.loads((HERE / "real" / f"{name}.json").read_text())["Blocks"])
        sim = answers(analyze_document(REPO / ROUNDS / rd / "pdf" / f"{name}.pdf", ["QUERIES"], response="sync",
                                       queries=list(asked))["Blocks"])
        for q, right in asked.items():
            ok = {w: key(got.get(q, "")) in map(key, right) for w, got in (("real", real), ("sim", sim))}
            total["asked"] += 1
            for w in ok:
                total[w] += ok[w]
            if verbose and not all(ok.values()):
                print(f"{name:28}{q:58} right {right[0]!r:36} {'ok   ' if ok['sim'] else 'WRONG'} sim {sim.get(q, '')!r:36} "
                      f"{'ok   ' if ok['real'] else 'WRONG'} real {real.get(q, '')!r}")
    return total


if __name__ == "__main__":
    t = score(sys.argv[1], "-v" in sys.argv)
    print(f"{sys.argv[1]}: {t['asked']} questions; right: this package {t['sim']}, real Textract {t['real']}")
