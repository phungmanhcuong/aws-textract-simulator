#!/usr/bin/env python3
"""FORMS: agreement of the simulator with the REAL Textract responses in benchmarks/forms (FeatureTypes FORMS + TABLES +
LAYOUT), per document and in total. No AWS call.

    python tools/forms_report.py [--set seed] [--misses]
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from textract_simulator import analyze_document  # noqa: E402
from textract_simulator.evaluation import by_page, form_pairs, forms_agreement  # noqa: E402

FORMS = ROOT / "benchmarks" / "forms"
BENCH = ROOT / "benchmarks" / "docx_vs_pdf_textract"


def documents(name: str) -> list:
    """(label, PDF, [real page responses]) of one set: <set>/<round>/<doc>.p<N>.json next to the round's pdf/."""
    out = []
    for rd in sorted(p for p in (FORMS / name).iterdir() if p.is_dir()):
        stems = sorted({p.name.rsplit(".p", 1)[0] for p in rd.glob("*.p*.json")})
        for stem in stems:
            pdf = next((c for c in (rd / "pdf" / f"{stem}.pdf", BENCH / rd.name / "pdf" / f"{stem}.pdf",
                                    ROOT / "tests/fixtures/docx/pdf" / f"{stem}.pdf") if c.exists()), None)
            files = sorted(rd.glob(f"{stem}.p*.json"), key=lambda p: int(p.name.rsplit(".p", 1)[1].split(".")[0]))
            out.append((f"{rd.name}/{stem}", pdf, [by_page(json.loads(p.read_text()))[0] for p in files]))
    return out


def rates(s: collections.Counter) -> dict:
    r = lambda a, b: (s[a] / s[b]) if s[b] else None
    return {"key_recall": r("keys_match", "keys_real"), "key_precision": r("keys_match", "keys_sim"),
            "value_given_key": r("values_match", "keys_match"), "pair_recall": r("values_match", "keys_real")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="seed")
    ap.add_argument("--misses", action="store_true", help="list real pairs the simulator lacks and its extra pairs")
    a = ap.parse_args()
    pct = lambda v: "    -" if v is None else f"{100 * v:5.1f}%"
    total = collections.Counter()
    print(f"{'document':42s} real  sim  key recall  key precis  value|key  pair recall")
    for label, pdf, real in documents(a.set):
        sim = analyze_document(pdf, ["FORMS", "TABLES", "LAYOUT"], response="sync")
        s = forms_agreement(sim, real)
        total.update(s)
        r = rates(s)
        print(f"{label:42s} {s['keys_real']:4d} {s['keys_sim']:4d}  " + "  ".join(f"{pct(v):>9s}" for v in r.values()))
        if a.misses:
            sp = [p for blocks in by_page(sim) for p in form_pairs(blocks)]
            rp = [p for blocks in real for p in form_pairs(blocks)]
            sk, rk = collections.Counter(k.lower() for k, _ in sp), collections.Counter(k.lower() for k, _ in rp)
            for k, v in rp:
                if not sk[k.lower()]:
                    print(f"      real only: {k[:50]!r} -> {v[:40]!r}")
            for k, v in sp:
                if not rk[k.lower()]:
                    print(f"      sim only:  {k[:50]!r} -> {v[:40]!r}")
            for k, v in rp:
                vs = [x for kk, x in sp if kk.lower() == k.lower()]
                if vs and v not in vs:
                    print(f"      value:     {k[:40]!r} real {v[:40]!r} sim {vs[0][:40]!r}")
    r = rates(total)
    print(f"{'TOTAL':42s} {total['keys_real']:4d} {total['keys_sim']:4d}  " + "  ".join(f"{pct(v):>9s}" for v in r.values()))


if __name__ == "__main__":
    sys.exit(main())
