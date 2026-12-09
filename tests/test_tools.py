"""The report and fitting scripts in tools/ that need no AWS, Word or Chrome: run on the real Textract responses kept
in this repository."""
import collections
import importlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from textract_simulator.core import confidence_data
from textract_simulator.evaluation import by_page, form_pairs

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "docx"
sys.path.insert(0, str(ROOT / "tools"))


def run(monkeypatch, capsys, name, *args):
    """Run tools/<name>.py's main() with these command line arguments; (module, return value, printed lines)."""
    tool = importlib.import_module(name)
    monkeypatch.setattr(sys, "argv", [f"{name}.py", *map(str, args)])
    code = tool.main()
    return tool, code, capsys.readouterr().out.splitlines()


def percents(line: str) -> list:
    return [float(v) for v in re.findall(r"(\d+\.\d)%", line)]


# --- real_report ------------------------------------------------------------------------------------------------

def test_real_report_prints_every_document_and_writes_the_same_numbers_as_json(monkeypatch, capsys, tmp_path):
    target = tmp_path / "report.json"
    tool, _, lines = run(monkeypatch, capsys, "real_report", "--json", target)
    documents = sorted(p.stem for p in (FIX / "documents").glob("*.docx"))
    rows = [ln for ln in lines if ln.startswith("docx/")]
    assert [ln.split()[0] for ln in rows] == [f"docx/{d}" for d in documents]
    for ln in rows:
        made, real = ln.split()[1].split("/")
        assert made == real                                           # as many pages as Word printed
    total = next(ln for ln in lines if ln.startswith("TOTAL"))
    assert total.split()[1] == f"{len(documents)}/{len(documents)}"
    assert percents(total)[0] > 95 and percents(total)[1] > 90        # words, lines

    report = json.loads(target.read_text())
    assert report["page_count_ok"] == f"{len(documents)}/{len(documents)}"
    assert [d["document"] for d in report["documents"]] == [f"docx/{d}.docx" for d in documents]
    assert all(d["pages_ok"] for d in report["documents"])
    assert f"{100 * report['total']['words']:5.1f}%" in total
    invoice = next(d for d in report["documents"] if d["document"] == "docx/invoice.docx")
    assert invoice["words"] == 1.0 and f"{100 * invoice['lines']:5.1f}%" in rows[documents.index("invoice")]
    assert any(ln.startswith("layout classes, real -> simulated:") and "'TEXT->TEXT'" in ln for ln in lines)
    boxes = {ln.split()[0]: int(ln.split()[1]) for ln in lines[lines.index(next(
        ln for ln in lines if ln.startswith("block "))) + 1:]}
    assert set(boxes) <= set(tool.BOX_KINDS) and boxes["word"] > boxes["line"] > boxes["cell"] > 0


def test_real_report_reads_real_pages_in_page_order():
    tool = importlib.import_module("real_report")
    pages = tool.real_pages(FIX, "s3_plain")
    files = sorted((FIX / "real" / "sync").glob("s3_plain.p*.json"), key=lambda p: int(p.name.split(".p")[1][:-5]))
    assert len(pages) == len(files) > 1
    assert [len(p) for p in pages] == [len(by_page(json.loads(f.read_text()))[0]) for f in files]
    assert tool.real_pages(FIX, "no_such_document") == []
    assert (tool.pct(None), tool.pct(0.5), tool.pct(1)) == ("    -", " 50.0%", "100.0%")


# --- compare_real -----------------------------------------------------------------------------------------------

def test_compare_real_page_by_page_summary(monkeypatch, capsys, tmp_path):
    target = tmp_path / "cmp.json"
    real = [FIX / "real" / "sync" / f"meeting_minutes.p{n}.json" for n in (1, 2)]
    _, _, lines = run(monkeypatch, capsys, "compare_real", FIX / "documents" / "meeting_minutes.docx", *real,
                      "--json", target)
    assert lines[0] == "pages: ours 2, real 2"
    assert [ln for ln in lines if ln.startswith("================ page")] == ["================ page 1",
                                                                             "================ page 2"]
    summary = json.loads(target.read_text())
    assert (summary["pages_ours"], summary["pages_real"]) == (2, 2)
    assert [p["page"] for p in summary["pages"]] == [1, 2]
    for page, path in zip(summary["pages"], real):
        blocks = json.loads(path.read_text())["Blocks"]
        assert page["words_real"] == sum(b["BlockType"] == "WORD" for b in blocks)
        assert page["lines_real"] == sum(b["BlockType"] == "LINE" for b in blocks)
        assert page["word_ratio"] > 0.9 and page["lines_same"] > 0.9 * page["lines_real"]
        assert page["tables_real"] == sum(b["BlockType"] == "TABLE" for b in blocks) == page["tables_ours"]
        assert all(v < 0.01 for v in page["geo_mean_abs"].values())
    words = [b["Confidence"] for p in real for b in json.loads(p.read_text())["Blocks"] if b["BlockType"] == "WORD"]
    assert summary["confidence"]["WORD"][0] == round(min(words), 1)
    assert summary["confidence"]["WORD"][2] == round(max(words), 1)


def test_compare_real_quiet_async_and_pages_only_one_side_has(monkeypatch, capsys, tmp_path):
    parts = [json.loads(p.read_text()) for p in sorted((FIX / "real" / "async").glob("financial_report.part*.json"))]
    merged = tmp_path / "financial_report.async.json"                   # the pages of GetDocumentAnalysis, joined
    merged.write_text(json.dumps({**parts[0], "Blocks": [b for part in parts for b in part["Blocks"]]}))
    _, _, lines = run(monkeypatch, capsys, "compare_real", FIX / "documents" / "financial_report.docx", merged,
                      "--async", "-q")
    assert lines[0] == "pages: ours 4, real 4"
    assert lines[1].startswith("top keys real: [") and "| ours: [" in lines[1]
    assert not any(ln.startswith("================ page") or "only in" in ln for ln in lines)   # -q: summary only
    assert lines[-1].startswith("real Confidence min/median/max:")

    pages = [FIX / "real" / "sync" / f"meeting_minutes.p{n}.json" for n in (1, 2)]
    _, _, lines = run(monkeypatch, capsys, "compare_real", FIX / "documents" / "meeting_minutes.docx", pages[0], "-q")
    assert lines[0] == "pages: ours 2, real 1" and "page 2: only in ours" in lines
    _, _, lines = run(monkeypatch, capsys, "compare_real", ROOT / "examples" / "invoice.docx", *pages, "-q")
    assert lines[0] == "pages: ours 1, real 2" and "page 2: only in real" in lines


def test_compare_real_runs_of_block_types():
    tool = importlib.import_module("compare_real")
    assert tool.runs(["PAGE", "LINE", "LINE", "WORD", "LINE"]) == "PAGEx1 LINEx2 WORDx1 LINEx1"
    assert tool.runs([]) == ""


# --- fit_confidence ---------------------------------------------------------------------------------------------

def test_fit_confidence_quantiles_and_pooling():
    tool = importlib.import_module("fit_confidence")
    values = [float(v) for v in range(101)]
    assert tool.quantiles(list(reversed(values))) == [float(p) for p in tool.POINTS]
    assert tool.quantiles([7.126]) == [7.13] * len(tool.POINTS)
    docs = [{"WORD": values[:60], "CELL": [50.0] * 9}, {"WORD": values[60:], "CELL": [90.0]}, {"PAGE": [1.0] * 9}]
    model = tool.fit(docs)
    assert list(model) == ["CELL", "WORD"]                             # PAGE: fewer than 10 values, left out
    assert model["WORD"] == [float(p) for p in tool.POINTS]
    assert model["CELL"][0] == 50.0 and model["CELL"][-1] == 90.0


def test_fit_confidence_reads_the_real_responses_of_the_repository():
    tool = importlib.import_module("fit_confidence")
    docs = tool.documents()
    assert "real/invoice" in docs and len(docs) > 100
    page = json.loads((FIX / "real" / "sync" / "invoice.p1.json").read_text())
    assert sorted(docs["real/invoice"]["WORD"]) == sorted(b["Confidence"] for b in page["Blocks"]
                                                          if b["BlockType"] == "WORD")
    with_forms = [d for d in docs.values() if "KEY_VALUE_SET" in d]
    assert with_forms                                                  # a pair counts once: VALUE blocks are left out
    assert tool.POINTS == confidence_data.POINTS
    assert set(tool.fit(list(docs.values()))) == set(confidence_data.QUANTILES)


def test_fit_confidence_check_compares_two_halves(monkeypatch, capsys):
    _, code, lines = run(monkeypatch, capsys, "fit_confidence", "--check")
    assert code is None and "two halves of" in lines[0]
    rows = {ln.split()[0]: [float(v) for v in re.findall(r"\d+\.\d\d", ln)] for ln in lines[1:]}
    assert {"WORD", "LINE", "CELL", "TABLE"} <= set(rows)
    p10a, p10b, p50a, p50b, p90a, p90b = rows["WORD"]
    assert abs(p50a - p50b) < 0.5 and p10a <= p50a <= p90a and p10b <= p50b <= p90b


def test_fit_confidence_writes_the_model_file(monkeypatch, capsys, tmp_path):
    tool = importlib.import_module("fit_confidence")
    real = tmp_path / "tests/fixtures/docx/real/sync"
    real.mkdir(parents=True)
    (tmp_path / "textract_simulator/core").mkdir(parents=True)
    blocks = [{"BlockType": "WORD", "Confidence": float(v)} for v in range(80, 100)]
    blocks += [{"BlockType": "KEY_VALUE_SET", "EntityTypes": ["VALUE"], "Confidence": 1.0}] * 20
    blocks += [{"BlockType": "PAGE"}, {"BlockType": "LINE", "Confidence": 99.0}]
    (real / "letter.p1.json").write_text(json.dumps({"Blocks": blocks[:15]}))
    (real / "letter.p2.json").write_text(json.dumps({"Blocks": blocks[15:]}))
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    _, code, lines = run(monkeypatch, capsys, "fit_confidence")
    assert code is None and lines == ["wrote confidence_data.py: 1 block types from 1 documents"]
    spec = importlib.util.spec_from_file_location("written", tmp_path / "textract_simulator/core/confidence_data.py")
    written = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(written)
    assert written.POINTS == tool.POINTS
    assert written.QUANTILES == {"WORD": tool.quantiles([float(v) for v in range(80, 100)])}


# --- fit_ink ----------------------------------------------------------------------------------------------------

def test_fit_ink_reports_each_specimen_font(monkeypatch, capsys):
    tool, code, lines = run(monkeypatch, capsys, "fit_ink")
    assert code == 0 and len(lines) == 2 * len(tool.FONTS)
    for (_, family), head, fitted in zip(tool.FONTS, lines[0::2], lines[1::2]):
        assert head.startswith(family)
        matched, of = map(int, re.search(r"words matched (\d+)/(\d+)", head).groups())
        assert 0.95 * of <= matched <= of
        assert percents(head)[0] > 80                                  # share of word boxes with IoU >= 0.75
        assert float(re.search(r"top error\| (\d+\.\d+) pt", head).group(1)) < 0.5
        tops, bottoms = (list(map(float, g.split(", "))) for g in re.findall(r"\(([\d., ]+)\)", fitted))
        assert len(tops) == 5 and len(bottoms) == 3
        assert tops == sorted(tops, reverse=True) or tops[0] - tops[1] < 0.02      # taller glyph classes reach higher
        assert bottoms == sorted(bottoms)                              # descenders reach lowest


def test_fit_ink_glyph_classes_and_box_overlap():
    tool = importlib.import_module("fit_ink")
    assert tool.classes("Able") == (0, 0) and tool.classes("ace") == (3, 0)
    assert tool.classes("in") == (1, 0) and tool.classes("tea") == (2, 0)
    assert tool.classes("...") == (4, 0) and tool.classes("page") == (3, 2) and tool.classes("a,") == (3, 1)
    assert tool.classes("été")[0] == 0                       # accented letters count as tall
    box = {"Left": 0.1, "Top": 0.1, "Width": 0.2, "Height": 0.1}
    half = dict(box, Left=0.2)
    assert tool.iou(box, box) == pytest.approx(1.0) and tool.iou(box, half) == pytest.approx(1 / 3)
    assert tool.iou(box, dict(box, Left=0.5)) == 0.0
    assert tool.iou(dict(box, Width=0), dict(box, Width=0)) == 0.0


# --- forms_report -----------------------------------------------------------------------------------------------

def test_forms_report_totals_are_the_sum_of_its_documents(monkeypatch, capsys):
    pytest.importorskip("pdfplumber")
    tool, _, lines = run(monkeypatch, capsys, "forms_report", "--misses")
    docs = tool.documents("seed")
    rows = [ln for ln in lines if not ln.startswith((" ", "document", "TOTAL"))]
    assert [ln.split()[0] for ln in rows] == [label for label, _, _ in docs]
    assert all(pdf is not None and pdf.exists() and real for _, pdf, real in docs)
    total = lines[-1].split()
    assert total[0] == "TOTAL"
    assert int(total[1]) == sum(int(ln.split()[1]) for ln in rows) == sum(
        len(form_pairs(page)) for _, _, real in docs for page in real)
    assert int(total[2]) == sum(int(ln.split()[2]) for ln in rows)
    recall, precision, value, pair = percents(lines[-1])
    assert recall > 80 and precision > 80 and value > 90 and pair <= recall
    notes = collections.Counter(ln.split(":")[0].strip() for ln in lines if ln.startswith("      "))
    assert set(notes) <= {"real only", "sim only", "value"} and notes["real only"] > 0


def test_forms_report_rates():
    tool = importlib.import_module("forms_report")
    counts = collections.Counter(keys_real=10, keys_sim=8, keys_match=6, values_match=3)
    assert tool.rates(counts) == {"key_recall": 0.6, "key_precision": 0.75, "value_given_key": 0.5, "pair_recall": 0.3}
    assert set(tool.rates(collections.Counter()).values()) == {None}
