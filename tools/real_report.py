#!/usr/bin/env python3
"""Agreement of the simulator with the REAL Textract responses in tests/fixtures/<format>/real/sync, per document and
in total (real output is the reference). No AWS call.

    python tools/real_report.py [--json report.json]
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from textract_simulator import analyze_document                                  # noqa: E402
from textract_simulator.evaluation import BOX_KINDS, agreement, by_page, rates   # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


def real_pages(fmt_dir: Path, name: str) -> list:
    files = [p for p in (fmt_dir / "real" / "sync").glob(f"{name}.p*.json") if re.search(r"\.p\d+\.json$", p.name)]
    files.sort(key=lambda p: int(re.search(r"\.p(\d+)\.json$", p.name).group(1)))
    return [by_page(json.loads(p.read_text()))[0] for p in files]


def pct(v):
    return "    -" if v is None else f"{100 * v:5.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    a = ap.parse_args()
    cols = ("words", "lines", "layout", "table_shape", "table_type", "table_title", "table_footer", "cell_text",
            "cell_entities", "selection")
    print(f"{'document':24s} pages  " + " ".join(f"{c[:11]:>11s}" for c in cols) + "   left_err  top_err")
    total, conf, rows, docs_ok, ndocs = collections.Counter(), collections.Counter(), [], 0, 0
    for fmt_dir in sorted(p for p in FIXTURES.iterdir() if (p / "documents").is_dir()):
        for doc in sorted((fmt_dir / "documents").iterdir()):
            pages = real_pages(fmt_dir, doc.stem)
            if not pages:
                continue
            sim = analyze_document(doc, response="sync")
            counts, c = agreement(sim, pages)
            ok = counts.pop("pages_ok")
            docs_ok += ok
            ndocs += 1
            total.update(counts)
            conf.update(c)
            r = rates(counts)
            rows.append({"document": f"{fmt_dir.name}/{doc.name}", "pages_ok": bool(ok), **r})
            print(f"{fmt_dir.name + '/' + doc.stem:24s} {sim['DocumentMetadata']['Pages']}/{len(pages):<3d} "
                  + " ".join(f"{pct(r[k]):>11s}" for k in cols)
                  + f"   {r['mean_left_error']:.4f}   {r['mean_top_error']:.4f}")
    r = rates(total)
    print(f"{'TOTAL':24s} {docs_ok}/{ndocs:<3d} " + " ".join(f"{pct(r[k]):>11s}" for k in cols)
          + f"   {r['mean_left_error']:.4f}   {r['mean_top_error']:.4f}")
    print("layout classes, real -> simulated:", {f"{a}->{b}": n for (a, b), n in conf.most_common()})
    print("\nboxes of matched blocks (total): mean |difference| in points on a 612 x 792 page, share with IoU >= 0.5 / 0.75")
    print(f"{'block':9s} {'n':>5s}   left    top  width height   IoU>=.5 IoU>=.75")
    for kind in BOX_KINDS:
        n = total[kind + "_n"]
        if n:
            d = [total[f"{kind}_d{k}"] / n * (612 if k in ("Left", "Width") else 792)
                 for k in ("Left", "Top", "Width", "Height")]
            print(f"{kind:9s} {n:5d} " + " ".join(f"{v:6.2f}" for v in d)
                  + f"   {pct(r[kind + '_box_iou50'])}  {pct(r[kind + '_box_iou75'])}")
    if a.json:
        Path(a.json).write_text(json.dumps({"documents": rows, "total": r, "page_count_ok": f"{docs_ok}/{ndocs}"}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
