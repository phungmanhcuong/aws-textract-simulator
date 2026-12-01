#!/usr/bin/env python3
"""Page-by-page differences between the simulator and REAL Textract output for one document (real is the reference).

    python tools/compare_real.py report.docx real/report.p1.json [real/report.p2.json ...]   # one sync response per page
    python tools/compare_real.py report.docx --async real/report.async.json                 # one merged async response

Prints block counts, block order, PAGE children, word/line differences, word box error, layout classes, tables
(grid, entity types, titles, footers) and selection elements per page.
"""
import argparse
import collections
import difflib
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from textract_simulator import analyze_document                                                   # noqa: E402
from textract_simulator.evaluation import best_match, by_page, layout_items, norm, table_grid      # noqa: E402


def runs(seq):
    out = []
    for t in seq:
        if out and out[-1][0] == t:
            out[-1][1] += 1
        else:
            out.append([t, 1])
    return " ".join(f"{t}x{n}" for t, n in out)


def compare_page(n, ours, real, summary, verbose=True):
    OB = {b["Id"]: b for b in ours}
    RB = {b["Id"]: b for b in real}
    P = lambda *a: print(*a) if verbose else None
    P(f"\n================ page {n}")
    oc = collections.Counter(b["BlockType"] for b in ours)
    rc = collections.Counter(b["BlockType"] for b in real)
    diff = {k: (oc.get(k, 0), rc.get(k, 0)) for k in sorted(set(oc) | set(rc)) if oc.get(k, 0) != rc.get(k, 0)}
    P("block counts differing (ours, real):", diff or "none")
    P("order real:", runs(b["BlockType"] for b in real)[:400])
    P("order ours:", runs(b["BlockType"] for b in ours)[:400])
    pr = [RB[i]["BlockType"] for i in real[0].get("Relationships", [{}])[0].get("Ids", [])] if real[0].get("Relationships") else []
    po = [OB[i]["BlockType"] for i in ours[0].get("Relationships", [{}])[0].get("Ids", [])] if ours[0].get("Relationships") else []
    P("PAGE children real:", runs(pr)[:300])
    P("PAGE children ours:", runs(po)[:300])
    # words
    rw = [b for b in real if b["BlockType"] == "WORD"]
    ow = [b for b in ours if b["BlockType"] == "WORD"]
    sm = difflib.SequenceMatcher(None, [w["Text"] for w in ow], [w["Text"] for w in rw], autojunk=False)
    only_real, only_ours = collections.Counter(), collections.Counter()
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op != "equal":
            only_ours.update(w["Text"] for w in ow[a0:a1])
            only_real.update(w["Text"] for w in rw[b0:b1])
    P(f"WORD sequence ratio {sm.ratio():.3f}  (ours {len(ow)}, real {len(rw)})")
    if only_real or only_ours:
        P("  only in real:", dict(only_real.most_common(15)))
        P("  only in ours:", dict(only_ours.most_common(15)))
    # geometry of matched words
    pairs = [(ow[a.a + k], rw[a.b + k]) for a in sm.get_matching_blocks() for k in range(a.size)]
    g = lambda w, key: w["Geometry"]["BoundingBox"][key]
    geo = {k: statistics.mean(abs(g(o, k) - g(r, k)) for o, r in pairs) if pairs else None
           for k in ("Left", "Top", "Width", "Height")}
    sgn = {k: statistics.median(g(o, k) - g(r, k) for o, r in pairs) if pairs else None for k in ("Left", "Top", "Width", "Height")}
    P("word box mean |ours-real|:", {k: round(v, 4) for k, v in geo.items() if v is not None},
      " median signed:", {k: round(v, 4) for k, v in sgn.items() if v is not None})
    # lines
    rl = [norm(b["Text"]) for b in real if b["BlockType"] == "LINE"]
    ol = [norm(b["Text"]) for b in ours if b["BlockType"] == "LINE"]
    same = sum(1 for t in rl if t in set(ol))
    P(f"LINEs: real {len(rl)}, ours {len(ol)}, real LINE texts also in ours: {same}/{len(rl)}")
    miss = [t for t in rl if t not in set(ol)][:8]
    if miss:
        P("  real LINEs not in ours:", miss)
        P("  ours LINEs not in real:", [t for t in ol if t not in set(rl)][:8])
    # layout
    rlay, olay = layout_items(real, RB), layout_items(ours, OB)
    conf = collections.Counter()
    mism = []
    for kind, t, b in rlay:
        m, s = best_match(t, olay)
        ok = m[0] if (m and s >= 0.6) else "-"
        conf[(kind, ok)] += 1
        if ok != kind:
            mism.append((kind, ok, t[:60]))
    P("layout real->ours:", dict(conf))
    for k in mism[:10]:
        P("  layout mismatch real", k[0], "ours", k[1], "|", k[2])
    for kind, t, b in rlay:
        if kind == "LIST":
            kids = [RB[i]["BlockType"] for rel in b.get("Relationships", []) for i in rel["Ids"] if i in RB]
            P("  real LAYOUT_LIST children:", collections.Counter(kids), "| in PAGE children:",
              sum(1 for rel in b.get("Relationships", []) for i in rel["Ids"] if i in set(real[0].get("Relationships", [{}])[0].get("Ids", []))))
    # tables
    rt = sorted([table_grid(b, RB) for b in real if b["BlockType"] == "TABLE"], key=lambda x: x["top"])
    ot = sorted([table_grid(b, OB) for b in ours if b["BlockType"] == "TABLE"], key=lambda x: x["top"])
    P(f"tables: real {len(rt)}, ours {len(ot)}")
    for i, r in enumerate(rt):
        o = ot[i] if i < len(ot) else None
        P(f"  real T{i + 1}: {r['rows']}x{r['cols']} {r['type']} top={r['top']} title={r.get('TABLE_TITLE')} footer={r.get('TABLE_FOOTER')} merged={r['merged']}")
        if o:
            P(f"  ours T{i + 1}: {o['rows']}x{o['cols']} {o['type']} top={o['top']} title={o.get('TABLE_TITLE')} footer={o.get('TABLE_FOOTER')} merged={o['merged']}")
        for rr in range(min(r["rows"], 4)):
            P("     real", list(zip(r["grid"][rr], r["ents"][rr])))
            if o and rr < o["rows"]:
                P("     ours", list(zip(o["grid"][rr], o["ents"][rr])))
        if r["rows"] > 4:
            P("     real last", list(zip(r["grid"][-1], r["ents"][-1])))
            if o:
                P("     ours last", list(zip(o["grid"][-1], o["ents"][-1])))
    # selection elements
    for name, blocks, BB in (("real", real, RB), ("ours", ours, OB)):
        sel = [b for b in blocks if b["BlockType"] == "SELECTION_ELEMENT"]
        parents = collections.Counter(p["BlockType"] for p in blocks for rel in p.get("Relationships") or []
                                      for i in rel["Ids"] if i in {s["Id"] for s in sel})
        P(f"SELECTION_ELEMENT {name}: {len(sel)} {collections.Counter(s['SelectionStatus'] for s in sel)} parents {dict(parents)}")
    summary.append({"page": n, "counts_diff": {k: list(v) for k, v in diff.items()}, "word_ratio": round(sm.ratio(), 4),
                    "words_ours": len(ow), "words_real": len(rw), "lines_real": len(rl), "lines_same": same,
                    "geo_mean_abs": {k: (round(v, 5) if v is not None else None) for k, v in geo.items()},
                    "layout_confusion": {f"{a}->{b}": c for (a, b), c in conf.items()},
                    "tables_real": len(rt), "tables_ours": len(ot)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("document")
    ap.add_argument("real", nargs="+")
    ap.add_argument("--async", dest="is_async", action="store_true")
    ap.add_argument("-q", action="store_true", help="summary only")
    ap.add_argument("--json", help="also write a JSON summary here")
    a = ap.parse_args()
    ours = analyze_document(a.document, response="async" if a.is_async else "sync")
    if a.is_async:
        real = json.load(open(a.real[0]))
        real_pages = by_page(real)
    else:
        real_pages = [by_page(json.load(open(f)))[0] for f in a.real]
    our_pages = by_page(ours)
    print(f"pages: ours {len(our_pages)}, real {len(real_pages)}")
    if a.is_async:
        print("top keys real:", [k for k in real], "| ours:", [k for k in ours])
    rk = collections.defaultdict(collections.Counter)
    ok = collections.defaultdict(collections.Counter)
    for pg in real_pages:
        for b in pg:
            rk[b["BlockType"]][tuple(b)] += 1
    for pg in our_pages:
        for b in pg:
            ok[b["BlockType"]][tuple(b)] += 1
    for t in sorted(set(rk) | set(ok)):
        miss = [k for k in ok.get(t, {}) if k not in rk.get(t, {})]
        if t in rk and miss:
            print(f"field order: {t} ours {miss[:2]} not seen in real {list(rk[t])[:2]}")
    summary = []
    for n in range(max(len(our_pages), len(real_pages))):
        if n < len(our_pages) and n < len(real_pages):
            compare_page(n + 1, our_pages[n], real_pages[n], summary, verbose=not a.q)
        else:
            print(f"page {n + 1}: only in {'ours' if n < len(our_pages) else 'real'}")
    conf = collections.defaultdict(list)
    for t in ("WORD", "LINE", "TABLE", "CELL", "LAYOUT_TEXT", "LAYOUT_TITLE", "LAYOUT_SECTION_HEADER"):
        vals = [b["Confidence"] for pg in real_pages for b in pg if b["BlockType"] == t and "Confidence" in b]
        if vals:
            conf[t] = [round(min(vals), 1), round(statistics.median(vals), 1), round(max(vals), 1)]
    print("\nreal Confidence min/median/max:", dict(conf))
    if a.json:
        Path(a.json).write_text(json.dumps({"pages_ours": len(our_pages), "pages_real": len(real_pages),
                                            "pages": summary, "confidence": conf}, indent=1))



if __name__ == "__main__":
    sys.exit(main())
