#!/usr/bin/env python3
"""Score routes to Textract-shaped output against ground truth that none of them produced.

  simulator       analyze_document(<doc>.docx, response="sync") from this package: reads the .docx
  PDF simulator   analyze_document(<doc>.pdf, response="sync"): reads the PDF's text layer
  PDF route       real Amazon Textract AnalyzeDocument (FeatureTypes LAYOUT + TABLES) on the same PDF, one
                  synchronous call per page (responses in real/)
Each simulator is compared with the PDF route; a document that exists only as a PDF has no .docx comparison.

Each round<N>/ folder holds one batch of test documents (the .docx files in documents/, every PDF in pdf/: Word's
exports and documents made straight as PDF, the PDF route's responses in real/, the generators in generators/) and
its ground truth:
  truth/<doc>.text.json    text layer of the PDF: the exact printed words per page, with their boxes
  truth/<doc>.truth.json   the data the generator used to build the document: headings, list items, tables, checkboxes
round<N>/first_measured.json keeps the scores of a round's first run, with the simulators as they were then.

    python benchmarks/docx_vs_pdf_textract/score.py                  # print the tables
    python benchmarks/docx_vs_pdf_textract/score.py --write          # also write results.json and RESULTS.md
    python benchmarks/docx_vs_pdf_textract/score.py --first round3   # score a new round once: first_measured.json
"""
from __future__ import annotations

import argparse
import collections
import difflib
import json
import random
import statistics
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

from textract_simulator import analyze_document  # noqa: E402
from textract_simulator.evaluation import by_page, form_pairs, text_of, without_forms  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "docx"

# key, label, group, higher is better
MEASURES = [
    ("text_f1", "T1 printed words, F1", "content", True),
    ("number_f1", "T2 printed words with a digit, F1", "content", True),
    ("cell_f1", "T3 table cell texts in order, F1", "content", True),
    ("tables_found", "T3 tables found", "content", True),
    ("table_shape", "T3 tables with the right rows and columns", "content", True),
    ("merge_recall", "T4 merged cells found", "content", True),
    ("header_rows", "T5 tables with the right header rows", "content", True),
    ("checkbox_state", "T6 checkbox states right", "content", True),
    ("heading_recall", "T7 headings found", "content", True),
    ("heading_precision", "T7 heading blocks that are headings", "content", True),
    ("list_recall", "T8 list items found", "content", True),
    ("field_recall", "F1 form fields found with the right value", "content", True),
    ("field_key_recall", "F1 form field labels found", "content", True),
    ("field_precision", "F1 key/value pairs that are form fields", "content", True),
    ("page_count", "P1 page count right", "layout", True),
    ("page_text_f1", "P2 printed words on the right page, F1", "layout", True),
    ("position_pt", "P3 word centre to the printed word, median pt", "layout", False),
]
TEXT_ONLY = ("text_f1", "number_f1", "page_count", "page_text_f1", "position_pt")

_CONV = str.maketrans({"—": "-", "–": "-", "‒": "-", "―": "-", "−": "-", "“": '"', "”": '"', "„": '"', "‟": '"',
                       "‘": "'", "’": "'", "‚": "'", "‛": "'"})


def tokens(text: str) -> list:
    """Words as content: NFKC, one form of dashes and quotes, case kept. A token without a letter or digit (a bullet,
    "|", a "____" line, a lone dash) is a reading convention, not content, and is left out on every side."""
    t = unicodedata.normalize("NFKC", text or "").translate(_CONV)
    return [w for w in t.split() if any(c.isalnum() for c in w)]


def key(text: str) -> str:
    return " ".join(tokens(text))


def _f1(truth: collections.Counter, got: collections.Counter):
    t, g = sum(truth.values()), sum(got.values())
    return 2 * sum((truth & got).values()) / (t + g) if t + g else None


# ----------------------------------------------------------------------------------------------- routes
def simulator_response(path: Path) -> dict:
    return analyze_document(path, response="sync")


def pdf_route_response(name: str, real_dir: Path, forms: bool = False) -> dict:
    """The real responses of a document, page after page. A round with form fields was requested with FORMS + TABLES
    + LAYOUT; forms=False gives what LAYOUT + TABLES alone returns (see evaluation.without_forms)."""
    files = sorted(real_dir.glob(f"{name}.p*.json"), key=lambda p: int(p.name.rsplit(".p", 1)[1].split(".")[0]))
    pages = [json.loads(p.read_text()) for p in files]
    return {"Blocks": [b for r in pages for b in (r if forms else without_forms(r))["Blocks"]]}


FORMS = ["FORMS", "TABLES", "LAYOUT"]


def form_measures(resp: dict, truth: dict) -> dict:
    """F1: the truth's form fields against the KEY_VALUE_SET pairs. A label is found when a pair's key reads the same
    (case and a trailing colon aside, similarity 0.9); the field is right when that pair's value is the printed value
    ("" for a blank, the box's state for a checkbox). Precision: the share of pairs whose key is a truth label."""
    want = truth.get("fields") or []
    if not want:
        return {}
    k = lambda s: key(s).lower().rstrip(":").strip()
    got = [(k(a), b) for blocks in by_page(resp) for a, b in form_pairs(blocks)]
    used, labels, right = set(), 0, 0
    for f in want:
        tk = k(f["key"])
        tv = {"checkbox": "[X]" if f["value"] == "SELECTED" else "[ ]", "blank": ""}.get(f["kind"], key(f["value"]))
        best, score_, value_ok = None, 0.9, False
        for j, (gk, gv) in enumerate(got):
            if j in used or not gk:
                continue
            s = difflib.SequenceMatcher(None, tk, gk, autojunk=False).ratio()
            ok = (gv == tv) if f["kind"] != "text" else (key(gv) == tv)
            if s > score_ or (s >= score_ and best is not None and ok and not value_ok):
                best, score_, value_ok = j, s, ok
        if best is not None:
            used.add(best)
            labels += 1
            right += value_ok
    return {"field_recall": right / len(want), "field_key_recall": labels / len(want),
            "field_precision": labels / len(got) if got else None}


# ----------------------------------------------------------------------------------------------- measures
def text_measures(resp: dict, layer: dict) -> dict:
    """T1, T2 over the whole document; P1 page count; P2 the same words on the same page; P3 distance from each
    correctly read word to the nearest printed word with the same text on that page (median, points)."""
    got = [[(b["Text"], b["Geometry"]["BoundingBox"]) for b in blocks if b["BlockType"] == "WORD"]
           for blocks in by_page(resp)]
    truth = layer["pages"]
    tt = collections.Counter(t for p in truth for w in p["words"] for t in tokens(w[4]))
    gt = collections.Counter(t for p in got for w in p for t in tokens(w[0]))
    digits = lambda c: collections.Counter({k: v for k, v in c.items() if any(ch.isdigit() for ch in k)})
    m = {"text_f1": _f1(tt, gt), "number_f1": _f1(digits(tt), digits(gt)), "page_count": float(len(got) == len(truth))}
    match = total = 0
    for i in range(max(len(got), len(truth))):
        a = collections.Counter(t for w in (truth[i]["words"] if i < len(truth) else []) for t in tokens(w[4]))
        b = collections.Counter(t for w in (got[i] if i < len(got) else []) for t in tokens(w[0]))
        match += sum((a & b).values())
        total += sum(a.values()) + sum(b.values())
    m["page_text_f1"] = 2 * match / total if total else None
    dists = []
    for page, words in zip(truth, got):
        pool = collections.defaultdict(list)
        for x0, y0, x1, y1, t in page["words"]:
            if key(t):
                pool[key(t)].append(((x0 + x1) / 2, (y0 + y1) / 2))
        for t, g in words:
            cands = pool.get(key(t))
            if cands:
                cx = (g["Left"] + g["Width"] / 2) * page["width"]
                cy = (g["Top"] + g["Height"] / 2) * page["height"]
                j = min(range(len(cands)), key=lambda n: (cands[n][0] - cx) ** 2 + (cands[n][1] - cy) ** 2)
                px, py = cands.pop(j)
                dists.append(((px - cx) ** 2 + (py - cy) ** 2) ** 0.5)
    m["position_pt"] = statistics.median(dists) if dists else None
    return m


def fragments(resp: dict) -> list:
    """Every TABLE of a response: page, logical rows (a merged cell's text once, at its top-left), column count, leading
    header rows (rows with a COLUMN_HEADER cell) and merged spans (0-based row, column, row span, column span)."""
    out = []
    for pi, blocks in enumerate(by_page(resp)):
        B = {b["Id"]: b for b in blocks}
        for t in blocks:
            if t["BlockType"] != "TABLE":
                continue
            rels = t.get("Relationships") or []
            cells = [B[i] for r in rels if r["Type"] == "CHILD" for i in r["Ids"]
                     if i in B and B[i]["BlockType"] == "CELL"]
            if not cells:
                continue
            nr = max(c["RowIndex"] for c in cells)
            nc = max(c["ColumnIndex"] for c in cells)
            grid = [[""] * nc for _ in range(nr)]
            head = [False] * nr
            for c in cells:
                grid[c["RowIndex"] - 1][c["ColumnIndex"] - 1] = text_of(c, B)
                if "COLUMN_HEADER" in (c.get("EntityTypes") or []):
                    head[c["RowIndex"] - 1] = True
            covered, merges = set(), []
            for r in rels:
                if r["Type"] != "MERGED_CELL":
                    continue
                for mid in r["Ids"]:
                    m = B.get(mid)
                    if m is None:
                        continue
                    r0, c0, rs, cs = m["RowIndex"] - 1, m["ColumnIndex"] - 1, m["RowSpan"], m["ColumnSpan"]
                    merges.append((r0, c0, rs, cs))
                    span = [(i, j) for i in range(r0, min(r0 + rs, nr)) for j in range(c0, min(c0 + cs, nc))]
                    grid[r0][c0] = " ".join(grid[i][j] for i, j in span if grid[i][j])
                    covered.update(s for s in span if s != (r0, c0))
            nhead = 0
            while nhead < nr and head[nhead]:
                nhead += 1
            out.append({"page": pi, "ncols": nc, "header_rows": nhead, "merges": merges,
                        "rows": [[grid[i][j] for j in range(nc) if (i, j) not in covered] for i in range(nr)]})
    return out


def _cells(rows: list) -> list:
    return [k for row in rows for k in (key(c) for c in row) if k]


def table_measures(resp: dict, truth: dict) -> dict:
    """T3 cell texts: each truth table against the TABLEs whose cells mostly come from it (pages joined, repeated
    header rows counted once), aligned in row order; cells of TABLEs that match no truth table count as wrong output.
    T4 merged spans within the table's first page; T5 leading header rows."""
    ttabs = truth.get("tables") or []
    frags = fragments(resp)
    if not ttabs:
        extra = sum(len(_cells(f["rows"])) for f in frags)
        return {"cell_f1": 0.0 if extra else None}
    tsets = [collections.Counter(_cells([[c for c in row if c is not None] for row in t["cells"]])) for t in ttabs]
    assigned, extra = collections.defaultdict(list), 0
    for f in frags:
        fs = collections.Counter(_cells(f["rows"]))
        n = sum(fs.values())
        best, score = None, 0.0
        for ti, ts in enumerate(tsets):
            s = sum((fs & ts).values()) / n if n else 0.0
            if s > score:
                best, score = ti, s
        if best is not None and score >= 0.3:
            assigned[best].append(f)
        else:
            extra += n
    tm = om = mm = found = shape = heads = mtotal = mfound = 0
    for ti, t in enumerate(ttabs):
        trows = [[c for c in row if c is not None] for row in t["cells"]]
        ncols = max((len(row) for row in t["cells"]), default=0)
        hr = int(t.get("header_rows") or 0)
        spans = [tuple(m) for m in t.get("merges") or [] if m[2] * m[3] > 1]
        fl = assigned.get(ti, [])
        rows: list = []
        heads_t = [_cells([r]) for r in trows[:hr]]
        for k, f in enumerate(fl):
            fr = f["rows"]
            while k and fr and _cells([fr[0]]) in heads_t:
                fr = fr[1:]
            rows += fr
        ts, os_ = _cells(trows), _cells(rows)
        mm += sum(b.size for b in difflib.SequenceMatcher(None, ts, os_, autojunk=False).get_matching_blocks())
        tm += len(ts)
        om += len(os_)
        if not fl:
            mtotal += len(spans)
            continue
        found += 1
        shape += int(len(rows) == len(trows) and all(f["ncols"] == ncols for f in fl))
        heads += int(fl[0]["header_rows"] == hr)
        first = [s for s in spans if s[0] + s[2] <= len(fl[0]["rows"])]
        mtotal += len(first)
        mfound += sum(s in set(fl[0]["merges"]) for s in first)
    om += extra
    n = len(ttabs)
    return {"cell_f1": 2 * mm / (tm + om) if tm + om else None, "tables_found": found / n, "table_shape": shape / n,
            "merge_recall": mfound / mtotal if mtotal else None, "header_rows": heads / n}


def _rows_in_order(blocks: list) -> list:
    """SELECTION_ELEMENTs of a page in reading order: rows by top (within 4 pt), left to right in a row."""
    sel = sorted((b for b in blocks if b["BlockType"] == "SELECTION_ELEMENT"),
                 key=lambda b: b["Geometry"]["BoundingBox"]["Top"])
    rows: list = []
    for b in sel:
        top = b["Geometry"]["BoundingBox"]["Top"]
        if rows and top - rows[-1][0] < 0.005:
            rows[-1][1].append(b)
        else:
            rows.append([top, [b]])
    return [b for _, row in rows for b in sorted(row, key=lambda b: b["Geometry"]["BoundingBox"]["Left"])]


def checkbox_measures(resp: dict, truth: dict) -> dict:
    """T6: states of the checkboxes in tables, in document order (TABLES alone returns no other checkboxes, on either
    route)."""
    want = [bool(c["checked"]) for c in truth.get("checkboxes") or [] if c.get("in_table")]
    if not want:
        return {}
    got = [b["SelectionStatus"] == "SELECTED" for blocks in by_page(resp) for b in _rows_in_order(blocks)]
    if len(got) == len(want):
        ok = sum(a == b for a, b in zip(want, got))
    else:
        yn = lambda v: "".join("Y" if x else "N" for x in v)
        ok = sum(b.size for b in difflib.SequenceMatcher(None, yn(want), yn(got), autojunk=False).get_matching_blocks())
    return {"checkbox_state": ok / len(want)}


def _pairs(truth_texts: list, got_texts: list, ratio: float = 0.9) -> int:
    """One-to-one matches between truth texts (each a tuple of accepted forms) and output texts by similarity."""
    used, n = set(), 0
    for forms in truth_texts:
        best, score = None, ratio
        for j, g in enumerate(got_texts):
            if j in used or not g:
                continue
            s = max(difflib.SequenceMatcher(None, f, g, autojunk=False).ratio() for f in forms)
            if s >= score:
                best, score = j, s
        if best is not None:
            used.add(best)
            n += 1
    return n


def layout_measures(resp: dict, truth: dict) -> dict:
    """T7 headings: LAYOUT_TITLE / LAYOUT_SECTION_HEADER blocks against truth headings; T8 list items: LAYOUT_LIST items
    against truth list items (with or without the printed number)."""
    heads_t = [(key(h["text"]),) for h in truth.get("headings") or [] if key(h["text"])]
    items_t = [(key(i["text"]), key(f"{i.get('label') or ''} {i['text']}")) for i in truth.get("list_items") or []
               if key(i["text"])]
    heads_g, items_g = [], []
    for blocks in by_page(resp):
        B = {b["Id"]: b for b in blocks}
        for b in blocks:
            if b["BlockType"] in ("LAYOUT_TITLE", "LAYOUT_SECTION_HEADER"):
                heads_g.append(key(text_of(b, B)))
            elif b["BlockType"] == "LAYOUT_LIST":
                items_g += [key(text_of(B[i], B)) for r in b.get("Relationships") or [] if r["Type"] == "CHILD"
                            for i in r["Ids"] if i in B]
    m = {}
    if heads_t:
        n = _pairs(heads_t, heads_g)
        m["heading_recall"] = n / len(heads_t)
        m["heading_precision"] = n / len(heads_g) if heads_g else None
    if items_t:
        m["list_recall"] = _pairs(items_t, items_g) / len(items_t)
    return m


def measure(resp: dict, layer: dict, truth: dict = None) -> dict:
    m = dict.fromkeys(k for k, *_ in MEASURES)
    m.update(text_measures(resp, layer))
    if truth is not None:
        m.update(table_measures(resp, truth))
        m.update(checkbox_measures(resp, truth))
        m.update(layout_measures(resp, truth))
    return m


def compare(sim: list, pdf: list, higher: bool, n: int = 10000, seed: int = 0):
    """Mean per-document difference (positive = simulator better) with a bootstrap 95% interval over documents."""
    pairs = [(a, b) for a, b in zip(sim, pdf) if a is not None and b is not None]
    if not pairs:
        return None
    d = [(a - b) if higher else (b - a) for a, b in pairs]
    rnd = random.Random(seed)
    means = sorted(statistics.fmean(rnd.choices(d, k=len(d))) for _ in range(n))
    lo, hi = means[int(0.025 * n)], means[int(0.975 * n) - 1]
    return {"n": len(pairs), "simulator": statistics.fmean(a for a, _ in pairs),
            "pdf_route": statistics.fmean(b for _, b in pairs), "difference": statistics.fmean(d), "low": lo,
            "high": hi, "verdict": "simulator better" if lo > 0 else "PDF route better" if hi < 0 else
            "no clear difference"}


# ----------------------------------------------------------------------------------------------- run
def rounds() -> list:
    return sorted((p for p in HERE.glob("round*") if p.is_dir()), key=lambda p: int(p.name[5:]))


def round_docs(rd: Path) -> list:
    return sorted(p.name[:-len(".truth.json")] for p in (rd / "truth").glob("*.truth.json"))


def producers(rd: Path) -> dict:
    """Each document's PDF producer: round<N>/producers.json, else Word for a .docx and "pdf" for the rest."""
    pf = rd / "producers.json"
    if pf.exists():
        return json.loads(pf.read_text())
    return {n: "word" if (rd / "documents" / f"{n}.docx").exists() else "pdf" for n in round_docs(rd)}


def by_producer(rows: dict, prod: dict, keys: list) -> dict:
    out = {}
    for p in sorted(set(prod.values())):
        sub = {n: r for n, r in rows.items() if prod.get(n) == p}
        out[p] = {"documents": sorted(sub), "verdicts": verdicts(sub, keys),
                  "verdicts_pdf": verdicts(sub, keys, "pdf_simulator")}
    return out


def score_round(rd: Path, pdf: bool = True) -> dict:
    """pdf=False leaves the PDF simulator out (it needs pdfplumber, the [pdf] extra)."""
    return score_set(round_docs(rd), rd / "documents", rd / "truth", rd / "real", True, rd / "pdf" if pdf else None)


def _timed(path: Path):
    t0 = time.perf_counter()
    resp = simulator_response(path)
    return resp, time.perf_counter() - t0


def score_set(names: list, docx_dir: Path, layer_dir: Path, real_dir: Path, with_truth: bool,
              pdf_dir: Path = None) -> dict:
    rows = {}
    for name in names:
        layer = json.loads((layer_dir / f"{name}.text.json").read_text())
        truth = json.loads((layer_dir / f"{name}.truth.json").read_text()) if with_truth else None
        fields = bool(truth and truth.get("fields"))
        row = {"simulator": None, "pdf_simulator": None, "pages": len(layer["pages"]), "simulator_seconds": 0.0,
               "pdf_simulator_seconds": 0.0,
               "pdf_route": measure(pdf_route_response(name, real_dir), layer, truth)}
        if fields:
            row["pdf_route"].update(form_measures(pdf_route_response(name, real_dir, forms=True), truth))
        if (docx_dir / f"{name}.docx").exists():
            sim, row["simulator_seconds"] = _timed(docx_dir / f"{name}.docx")
            row["simulator"] = measure(sim, layer, truth)
            if fields:
                row["simulator"].update(form_measures(
                    analyze_document(docx_dir / f"{name}.docx", FORMS, response="sync"), truth))
        if pdf_dir is not None and (pdf_dir / f"{name}.pdf").exists():
            sim, row["pdf_simulator_seconds"] = _timed(pdf_dir / f"{name}.pdf")
            row["pdf_simulator"] = measure(sim, layer, truth)
            if fields:
                row["pdf_simulator"].update(form_measures(
                    analyze_document(pdf_dir / f"{name}.pdf", FORMS, response="sync"), truth))
        if (docx_dir / f"{name}.html").exists():
            # the document's HTML source, read by the HTML simulator (Chrome printed it to the PDF the others read)
            sim, row["html_simulator_seconds"] = _timed(docx_dir / f"{name}.html")
            row["html_simulator"] = measure(sim, layer, truth)
            if fields:
                row["html_simulator"].update(form_measures(
                    analyze_document(docx_dir / f"{name}.html", FORMS, response="sync"), truth))
        rows[name] = row
    return rows


def verdicts(rows: dict, keys: list, route: str = "simulator") -> dict:
    """route ("simulator" = .docx, or "pdf_simulator") against the PDF route, per measure."""
    out = {}
    have = [r for r in rows.values() if r.get(route) is not None]
    for k, label, group, higher in MEASURES:
        if k in keys:
            # rows kept from a round's first run may lack measures added later (form fields): those count as absent
            c = compare([r[route].get(k) for r in have], [r["pdf_route"].get(k) for r in have], higher)
            if c:
                out[k] = {"label": label, "group": group, **c}
    return out


def _fmt(k: str, v) -> str:
    if v is None:
        return "-"
    return f"{v:.2f}" if k == "position_pt" else f"{100 * v:.1f}%"


def _dfmt(k: str, v: float) -> str:
    return f"{v:+.2f} pt" if k == "position_pt" else f"{100 * v:+.1f}"


def verdict_table(vs: dict, name: str = "Simulator") -> str:
    lines = [f"| Measure | {name} | PDF route | {name} minus PDF route [95% interval] | Documents | Verdict |",
             "|---|---|---|---|---|---|"]
    for k, v in vs.items():
        diff = f"{_dfmt(k, v['difference'])} [{_dfmt(k, v['low'])}, {_dfmt(k, v['high'])}]"
        if k == "position_pt":
            diff += " (closer)"
        lines.append(f"| {v['label']} | {_fmt(k, v['simulator'])} | {_fmt(k, v['pdf_route'])} | {diff} | {v['n']} | "
                     f"{v['verdict']} |")
    return "\n".join(lines)


def document_table(rows: dict, keys: list, route: str = "simulator") -> str:
    labels = {k: label.split(" ", 1)[0] for k, label, *_ in MEASURES}
    lines = ["| Document | Pages | " + " | ".join(f"{labels[k]} {k}" for k in keys) + " |",
             "|---|---|" + "---|" * len(keys)]
    for name, r in rows.items():
        if r.get(route) is None:
            continue
        cells = [f"{_fmt(k, r[route].get(k))} / {_fmt(k, r['pdf_route'].get(k))}" for k in keys]
        lines.append(f"| {name} | {r['pages']} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def first_run(name: str) -> None:
    """Score a new round once, with the code as committed, and keep it: round<N>/first_measured.json."""
    rd = HERE / name
    out = rd / "first_measured.json"
    if out.exists():
        sys.exit(f"{out.name} exists: a round is scored once")
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    if git("status", "--porcelain", "--", "textract_simulator"):
        sys.exit("textract_simulator/ has uncommitted changes: commit first, so the code id names what ran")
    keys = [k for k, *_ in MEASURES]
    rows = score_round(rd)
    first = {"code": git("rev-parse", "--short", "HEAD"),
             "note": f"{name} scored once, with the simulators as they were before these documents were seen",
             "documents": rows, "verdicts": verdicts(rows, keys), "verdicts_pdf": verdicts(rows, keys, "pdf_simulator"),
             "verdicts_html": verdicts(rows, keys, "html_simulator"), "producers": producers(rd)}
    first["by_producer"] = by_producer(rows, first["producers"], keys)
    out.write_text(json.dumps(first, indent=1))
    print(f"{name}: first run with code {first['code']}")
    print(verdict_table(first["verdicts"], ".docx simulator"))
    print(verdict_table(first["verdicts_pdf"], "PDF simulator"))
    if first["verdicts_html"]:
        print(verdict_table(first["verdicts_html"], "HTML simulator"))
    for p, v in first["by_producer"].items():
        print(f"\n{p} ({len(v['documents'])} documents)")
        if v["verdicts"]:
            print(verdict_table(v["verdicts"], ".docx simulator"))
        print(verdict_table(v["verdicts_pdf"], "PDF simulator"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="write results.json and RESULTS.md")
    ap.add_argument("--first", metavar="ROUND",
                    help="score a new round once and keep it (round<N>/first_measured.json)")
    a = ap.parse_args()
    if a.first:
        return first_run(a.first)
    keys = [k for k, *_ in MEASURES]
    res = {"rounds": {}}
    for rd in rounds():
        rows = score_round(rd)
        first = json.loads((rd / "first_measured.json").read_text()) if (rd / "first_measured.json").exists() else None
        res["rounds"][rd.name] = {"documents": rows, "verdicts": verdicts(rows, keys),
                                  "verdicts_pdf": verdicts(rows, keys, "pdf_simulator"), "first_measured": first}
        print(f"{rd.name}: {len(rows)} documents, {sum(r['pages'] for r in rows.values())} pages (current code)")
        print(verdict_table(res["rounds"][rd.name]["verdicts"], ".docx simulator"))
        print(verdict_table(res["rounds"][rd.name]["verdicts_pdf"], "PDF simulator"))
    claim = [r for r in res["rounds"] if (HERE / r / "first_measured.json").exists()][-1:]
    res["claim_round"] = claim[0] if claim else None
    tnames = sorted(p.name[:-len(".text.json")] for p in (HERE / "tuning").glob("*.text.json"))
    tuning = score_set(tnames, FIXTURES / "documents", HERE / "tuning", FIXTURES / "real" / "sync", False,
                       FIXTURES / "pdf")
    res["tuning"] = {"documents": tuning, "verdicts": verdicts(tuning, list(TEXT_ONLY)),
                     "verdicts_pdf": verdicts(tuning, list(TEXT_ONLY), "pdf_simulator")}
    print(f"\ntuning documents (the simulator was built on them): {len(tuning)}")
    print(verdict_table(res["tuning"]["verdicts"], ".docx simulator"))
    print(verdict_table(res["tuning"]["verdicts_pdf"], "PDF simulator"))
    if a.write:
        (HERE / "results.json").write_text(json.dumps(res, indent=1))
        (HERE / "RESULTS.md").write_text(report(res, keys))


def _cost_lines(rd: Path, rows: dict) -> list:
    t = json.loads((rd / "timings.json").read_text()) if (rd / "timings.json").exists() else {}
    docx_rows = [r for r in rows.values() if r["simulator"] is not None]
    pdf_rows = [r for r in rows.values() if r.get("pdf_simulator") is not None]
    sim_s = sum(r["simulator_seconds"] for r in docx_rows)
    pdf_s = sum(r["pdf_simulator_seconds"] for r in pdf_rows)
    we, tx, n = sum(t.get("word_export", {}).values()), sum(t.get("textract", {}).values()), t.get("textract_pages", 0)
    return [f"- {rd.name}: .docx simulator {sim_s:.2f} s for {len(docx_rows)} documents, PDF simulator {pdf_s:.2f} s "
            f"for {len(pdf_rows)} PDFs; PDF route: Word export {we:.0f} s, Textract {tx:.0f} s for {n} pages, about "
            f"${0.015 * n:.2f}."]


def _route_sections(shown: dict, claim: str, keys: list) -> list:
    parts = []
    for route, vkey, name in (("simulator", "verdicts", ".docx simulator"),
                              ("pdf_simulator", "verdicts_pdf", "PDF simulator")):
        n = sum(r.get(route) is not None for r in shown["documents"].values())
        if not n or not shown.get(vkey):
            continue
        what = "Word documents" if route == "simulator" else "PDFs"
        parts += [f"### {name} vs. PDF route ({n} {what})", "", verdict_table(shown[vkey], name), ""]
    parts += ["T = what the document says (content), P = where and on which page it is printed (layout).", ""]
    for route, name in (("simulator", ".docx simulator"), ("pdf_simulator", "PDF simulator")):
        if any(r.get(route) is not None for r in shown["documents"].values()):
            parts += [f"### Per document, {claim} ({name} / PDF route)", "",
                      document_table(shown["documents"], keys[:6], route), "",
                      document_table(shown["documents"], keys[6:], route), ""]
    return parts


def first_runs(res: dict, keys: list) -> list:
    """Every round's first run in one table, and the PDF simulator's first runs pooled over rounds 4 onward (each
    document scored once, before it was seen; the code changed between rounds)."""
    lines = ["## First runs, round by round", "",
             "Each round scored once, before its documents were seen, with the code named; counts of measures by "
             "verdict (PDF simulator vs. PDF route; .docx simulator vs. PDF route where the round has .docx files).",
             "",
             "| Round | Code | Producers | PDF sim: better / route better / no clear difference | .docx sim: better / "
             "route better / no clear difference |", "|---|---|---|---|---|"]
    pooled = {}
    for name, r in res["rounds"].items():
        f = r.get("first_measured")
        if not f:
            continue
        prods = sorted(set(producers(HERE / name).values()))

        def count(v):
            if not v:
                return "-"
            c = [sum(x["verdict"] == w for x in v.values())
                 for w in ("simulator better", "PDF route better", "no clear difference")]
            return " / ".join(str(n) for n in c)
        lines.append(f"| {name} | {f['code']} | {', '.join(prods)} | {count(f.get('verdicts_pdf'))} | "
                     f"{count(f.get('verdicts'))} |")
        if int(name[5:]) >= 4 and not (HERE / name / "HOLDOUT.md").exists():
            pooled.update({f"{name}/{d}": v for d, v in f["documents"].items()})
    lines.append("")
    if pooled:
        vs = verdicts(pooled, keys, "pdf_simulator")
        lines += [f"### PDF simulator, first runs of rounds 4 onward pooled ({len(pooled)} documents)", "",
                  "Progress, not a claim: each document was new when scored, but the code was improved between rounds.",
                  "", verdict_table(vs, "PDF simulator"), ""]
    return lines


def report(res: dict, keys: list) -> str:
    claim = res["claim_round"]
    cur = res["rounds"][claim]
    first = cur["first_measured"]
    shown = first or {"documents": cur["documents"], "verdicts": cur["verdicts"], "verdicts_pdf": cur["verdicts_pdf"]}
    parts = [
        "# Simulators vs. \"PDF + real Textract\"",
        "",
        "Generated by `score.py` from the files in this folder: `python benchmarks/docx_vs_pdf_textract/score.py "
        "--write`.",
        "",
        "## Set-up",
        "",
        "- **.docx simulator:** `analyze_document(<doc>.docx, response=\"sync\")`, reading the .docx.",
        "- **PDF simulator:** `analyze_document(<doc>.pdf, response=\"sync\")`, reading the PDF's text layer and page "
        "layout (the `[pdf]` extra). It was developed on the PDFs of rounds 1 and 2 and of the fixture documents; "
        "round 3 is the first set it had not seen.",
        "- **PDF route:** real Amazon Textract AnalyzeDocument with FeatureTypes LAYOUT + TABLES on each page of the "
        "PDF (ap-southeast-1, one synchronous call per page). For a .docx, Microsoft Word for Mac exports the PDF "
        "first (tracked changes accepted).",
        "- **Test documents:** batches of 10 documents written by generator scripts that Google Gemini (Neon, high "
        "thinking) wrote for this test (`round<N>/generators/`): .docx files (python-docx) and, from round 3, PDFs "
        "made straight by reportlab, a second PDF producer. A round is scored once, with the simulators as they are "
        "before anyone looks at its documents (`round<N>/first_measured.json`); what that run shows may be fixed "
        "afterwards, and only a later round of new documents can confirm a fix.",
        "- **Ground truth, made by none of the routes:** the printed words are the PDF's own text layer "
        "(`truth/*.text.json`); the structure is the data each generator used to build its document "
        "(`truth/*.truth.json`: headings, list items, tables with merged cells and header rows, checkboxes), checked "
        "against the documents before any route ran (`truth/VALIDATION.md`). The PDF simulator reads that same text "
        "layer, so for it the word measures (T1, T2, P1-P3) are close to circular; the structure measures (T3-T8) "
        "are its real test.",
        "- **Words are compared as content:** Unicode NFKC, one form of dashes and quotes, case kept; tokens without "
        "a letter or digit (bullets, \"|\", \"____\" lines) are left out on every side.",
        "- **Verdict:** per measure, the mean per-document difference with a bootstrap 95% interval over documents "
        "(10,000 resamples). \"Simulator better\" only when the whole interval is above 0, \"PDF route better\" "
        "when it is below 0, otherwise \"no clear difference\".",
        "",
        f"## Verdict: {claim}, documents the simulators had not seen (code {first['code'] if first else '?'})",
        "",
    ] + ([(HERE / claim / "HOLDOUT.md").read_text().strip(), ""] if (HERE / claim / "HOLDOUT.md").exists() else []) \
        + _route_sections(shown, claim, keys) + first_runs(res, keys)
    if first:
        parts += [f"### {claim} with the current code (these documents are no longer unseen: fixes were found on them)",
                  "", verdict_table(cur["verdicts"], ".docx simulator"), ""]
        if cur.get("verdicts_pdf"):
            parts += [verdict_table(cur["verdicts_pdf"], "PDF simulator"), ""]
    for name, r in res["rounds"].items():
        if name == claim:
            continue
        f = r["first_measured"]
        parts += ["", f"## {name}"]
        if f:
            parts += ["", f"First run of the .docx simulator, code {f['code']} (these documents unseen):", "",
                      verdict_table(f["verdicts"], ".docx simulator")]
        parts += ["", ".docx simulator with the current code (these documents are no longer unseen: fixes were found "
                  "on them):", "", verdict_table(r["verdicts"], ".docx simulator")]
        if r.get("verdicts_pdf") and not (f and f.get("verdicts_pdf")):
            parts += ["", "PDF simulator with the current code (developed on these PDFs, so not an unseen test):", "",
                      verdict_table(r["verdicts_pdf"], "PDF simulator")]
    parts += ["", "## Documents the simulators were built on (text measures only)", "",
              "The 10 documents in `tests/fixtures/docx` and their Word PDFs shaped the simulators' rules, so they are "
              "weaker evidence; they have no structure truth.", "",
              verdict_table(res["tuning"]["verdicts"], ".docx simulator"), ""]
    if res["tuning"].get("verdicts_pdf"):
        parts += [verdict_table(res["tuning"]["verdicts_pdf"], "PDF simulator"), ""]
    parts += ["## Cost and time", "",
              "AnalyzeDocument with Tables is listed at $0.015 per page for the first million pages, and Layout is "
              "free when used with Tables (AWS pricing page, US West (Oregon) example). The simulators need no network "
              "and no AWS account, and the PDF simulator no Word. Times on the same laptop; Textract through the AWS "
              "CLI, one call per page, one after another.", ""]
    for rd in rounds():
        parts += _cost_lines(rd, res["rounds"][rd.name]["documents"])
    notes = HERE / "notes.md"
    if notes.exists():
        parts += ["", notes.read_text().strip()]
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    sys.exit(main())
