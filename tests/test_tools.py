"""The report and fitting scripts in tools/ that need no AWS, Word or Chrome: run on the real Textract responses kept
in this repository.

Written as stories (mockkit): Given / When / Then."""
import collections
import importlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

from textract_simulator.core import confidence_data
from textract_simulator.evaluation import by_page, form_pairs

pytestmark = feature("The report scripts")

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

def test_real_report_prints_every_document_and_writes_the_same_numbers_as_json(story, monkeypatch, capsys, tmp_path):
    """The report shows every document, and the same numbers in its JSON."""
    story.given("the Word documents of the repository and real Textract's answers for them")
    with story.when("the report is made"):
        target = tmp_path / "report.json"
        tool, _, lines = run(monkeypatch, capsys, "real_report", "--json", target)
    with story.then("each document has a row, with as many pages as Word printed"):
        documents = sorted(p.stem for p in (FIX / "documents").glob("*.docx"))
        rows = [ln for ln in lines if ln.startswith("docx/")]
        assert [ln.split()[0] for ln in rows] == [f"docx/{d}" for d in documents]
        for ln in rows:
            made, real = ln.split()[1].split("/")
            assert made == real                                           # as many pages as Word printed
    with story.then("the total has more than 95% of the words and 90% of the lines"):
        total = next(ln for ln in lines if ln.startswith("TOTAL"))
        assert total.split()[1] == f"{len(documents)}/{len(documents)}"
        assert percents(total)[0] > 95 and percents(total)[1] > 90        # words, lines
    with story.then("the JSON has the same documents and numbers"):
        report = json.loads(target.read_text())
        assert report["page_count_ok"] == f"{len(documents)}/{len(documents)}"
        assert [d["document"] for d in report["documents"]] == [f"docx/{d}.docx" for d in documents]
        assert all(d["pages_ok"] for d in report["documents"])
        assert f"{100 * report['total']['words']:5.1f}%" in total
        invoice = next(d for d in report["documents"] if d["document"] == "docx/invoice.docx")
        assert invoice["words"] == 1.0 and f"{100 * invoice['lines']:5.1f}%" in rows[documents.index("invoice")]
    with story.then("layout classes and box errors are listed"):
        assert any(ln.startswith("layout classes, real -> simulated:") and "'TEXT->TEXT'" in ln for ln in lines)
        boxes = {ln.split()[0]: int(ln.split()[1]) for ln in lines[lines.index(next(
            ln for ln in lines if ln.startswith("block "))) + 1:]}
        assert set(boxes) <= set(tool.BOX_KINDS) and boxes["word"] > boxes["line"] > boxes["cell"] > 0


def test_real_report_reads_real_pages_in_page_order(story):
    """Page 10 comes after page 9."""
    story.given("a long document whose real pages are in files of their own")
    with story.when("they are read"):
        tool = importlib.import_module("real_report")
        pages = tool.real_pages(FIX, "s3_plain")
    with story.then("they are in the order of their numbers"):
        files = sorted((FIX / "real" / "sync").glob("s3_plain.p*.json"), key=lambda p: int(p.name.split(".p")[1][:-5]))
        assert len(pages) == len(files) > 1
        assert [len(p) for p in pages] == [len(by_page(json.loads(f.read_text()))[0]) for f in files]
    with story.then("a missing document has none"):
        assert tool.real_pages(FIX, "no_such_document") == []
    with story.then("percentages are written in one width"):
        assert (tool.pct(None), tool.pct(0.5), tool.pct(1)) == ("    -", " 50.0%", "100.0%")


# --- compare_real -----------------------------------------------------------------------------------------------

def test_compare_real_page_by_page_summary(story, monkeypatch, capsys, tmp_path):
    """Two responses are compared page by page."""
    story.given("a document of two pages, and real Textract's answers for them")
    with story.when("they are compared"):
        target = tmp_path / "cmp.json"
        real = [FIX / "real" / "sync" / f"meeting_minutes.p{n}.json" for n in (1, 2)]
        _, _, lines = run(monkeypatch, capsys, "compare_real", FIX / "documents" / "meeting_minutes.docx", *real,
                          "--json", target)
    with story.then("both pages are shown"):
        assert lines[0] == "pages: ours 2, real 2"
        assert [ln for ln in lines if ln.startswith("================ page")] == ["================ page 1",
                                                                                 "================ page 2"]
    with story.then("the JSON has both pages"):
        summary = json.loads(target.read_text())
        assert (summary["pages_ours"], summary["pages_real"]) == (2, 2)
        assert [p["page"] for p in summary["pages"]] == [1, 2]
    with story.then("counts are those of the real pages, and text and boxes agree"):
        for page, path in zip(summary["pages"], real):
            blocks = json.loads(path.read_text())["Blocks"]
            assert page["words_real"] == sum(b["BlockType"] == "WORD" for b in blocks)
            assert page["lines_real"] == sum(b["BlockType"] == "LINE" for b in blocks)
            assert page["word_ratio"] > 0.9 and page["lines_same"] > 0.9 * page["lines_real"]
            assert page["tables_real"] == sum(b["BlockType"] == "TABLE" for b in blocks) == page["tables_ours"]
            assert all(v < 0.01 for v in page["geo_mean_abs"].values())
    with story.then("the confidence range is the real one"):
        words = [b["Confidence"] for p in real for b in json.loads(p.read_text())["Blocks"] if b["BlockType"] == "WORD"]
        assert summary["confidence"]["WORD"][0] == round(min(words), 1)
        assert summary["confidence"]["WORD"][2] == round(max(words), 1)


def test_compare_real_quiet_async_and_pages_only_one_side_has(story, monkeypatch, capsys, tmp_path):
    """With -q there is a summary only, and a page that one side lacks is named."""
    story.given("the pages of a real job, joined")
    parts = [json.loads(p.read_text()) for p in sorted((FIX / "real" / "async").glob("financial_report.part*.json"))]
    merged = tmp_path / "financial_report.async.json"                   # the pages of GetDocumentAnalysis, joined
    merged.write_text(json.dumps({**parts[0], "Blocks": [b for part in parts for b in part["Blocks"]]}))
    with story.when("they are compared with -q"):
        _, _, lines = run(monkeypatch, capsys, "compare_real", FIX / "documents" / "financial_report.docx", merged,
                          "--async", "-q")
    with story.then("the output has the page count, the fields and the confidence, and no pages"):
        assert lines[0] == "pages: ours 4, real 4"
        assert lines[1].startswith("top keys real: [") and "| ours: [" in lines[1]
        assert not any(ln.startswith("================ page") or "only in" in ln for ln in lines)   # -q: summary only
        assert lines[-1].startswith("real Confidence min/median/max:")
    pages = [FIX / "real" / "sync" / f"meeting_minutes.p{n}.json" for n in (1, 2)]
    with story.when("a document of two pages is compared with one real page"):
        _, _, lines = run(monkeypatch, capsys, "compare_real", FIX / "documents" / "meeting_minutes.docx", pages[0], "-q")
    with story.then("the page only the simulator has is named"):
        assert lines[0] == "pages: ours 2, real 1" and "page 2: only in ours" in lines
    with story.when("a document of one page is compared with two real pages"):
        _, _, lines = run(monkeypatch, capsys, "compare_real", ROOT / "examples" / "invoice.docx", *pages, "-q")
    with story.then("the page only the real answer has is named"):
        assert lines[0] == "pages: ours 1, real 2" and "page 2: only in real" in lines


def test_compare_real_runs_of_block_types(story):
    """Equal blocks in a row are counted."""
    story.given("the block types PAGE LINE LINE WORD LINE, and none")
    tool = importlib.import_module("compare_real")
    with story.when("both are written short"):
        short = [tool.runs(kinds) for kinds in (["PAGE", "LINE", "LINE", "WORD", "LINE"], [])]
    with story.then("equal ones in a row are one entry with their number"):
        assert short == ["PAGEx1 LINEx2 WORDx1 LINEx1", ""]


# --- fit_confidence ---------------------------------------------------------------------------------------------

def test_fit_confidence_quantiles_and_pooling(story):
    """The confidence model is made of quantiles over all documents."""
    story.given("values from 0 to 100 in two documents, and a type with 9 values")
    tool = importlib.import_module("fit_confidence")
    values = [float(v) for v in range(101)]
    with story.when("quantiles are made of the values backwards, and of one value"):
        many, one = tool.quantiles(list(reversed(values))), tool.quantiles([7.126])
    with story.then("they are right, whatever the order"):
        assert many == [float(p) for p in tool.POINTS]
        assert one == [7.13] * len(tool.POINTS)
    with story.when("the model is fitted"):
        docs = [{"WORD": values[:60], "CELL": [50.0] * 9}, {"WORD": values[60:], "CELL": [90.0]}, {"PAGE": [1.0] * 9}]
        model = tool.fit(docs)
    with story.then("types with fewer than 10 values are left out"):
        assert list(model) == ["CELL", "WORD"]                             # PAGE: fewer than 10 values, left out
    with story.then("the documents count together"):
        assert model["WORD"] == [float(p) for p in tool.POINTS]
        assert model["CELL"][0] == 50.0 and model["CELL"][-1] == 90.0


def test_fit_confidence_reads_the_real_responses_of_the_repository(story):
    """The model in the package comes from the responses in the repository."""
    story.given("the real responses in the repository")
    with story.when("they are read"):
        tool = importlib.import_module("fit_confidence")
        docs = tool.documents()
    with story.then("there are more than 100, each with its own values"):
        assert "real/invoice" in docs and len(docs) > 100
        page = json.loads((FIX / "real" / "sync" / "invoice.p1.json").read_text())
        assert sorted(docs["real/invoice"]["WORD"]) == sorted(b["Confidence"] for b in page["Blocks"]
                                                              if b["BlockType"] == "WORD")
    with story.then("fields are among them"):
        with_forms = [d for d in docs.values() if "KEY_VALUE_SET" in d]
        assert with_forms                                                  # a pair counts once: VALUE blocks are left out
    with story.then("the package has the same points and types"):
        assert tool.POINTS == confidence_data.POINTS
        assert set(tool.fit(list(docs.values()))) == set(confidence_data.QUANTILES)


def test_fit_confidence_check_compares_two_halves(story, monkeypatch, capsys):
    """The check shows how stable the model is."""
    story.given("the real responses in the repository")
    with story.when("the check is run"):
        _, code, lines = run(monkeypatch, capsys, "fit_confidence", "--check")
    with story.then("it compares two halves of the documents"):
        assert code is None and "two halves of" in lines[0]
    with story.then("both halves have nearly the same median for words"):
        rows = {ln.split()[0]: [float(v) for v in re.findall(r"\d+\.\d\d", ln)] for ln in lines[1:]}
        assert {"WORD", "LINE", "CELL", "TABLE"} <= set(rows)
        p10a, p10b, p50a, p50b, p90a, p90b = rows["WORD"]
        assert abs(p50a - p50b) < 0.5 and p10a <= p50a <= p90a and p10b <= p50b <= p90b


def test_fit_confidence_writes_the_model_file(story, monkeypatch, capsys, tmp_path):
    """The script writes the module the package imports."""
    story.given("a repository with one document of two pages")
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
    with story.when("the script is run"):
        _, code, lines = run(monkeypatch, capsys, "fit_confidence")
    with story.then("it says what it wrote"):
        assert code is None and lines == ["wrote confidence_data.py: 1 block types from 1 documents"]
    with story.then("the module has the quantiles of the words"):
        spec = importlib.util.spec_from_file_location("written", tmp_path / "textract_simulator/core/confidence_data.py")
        written = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(written)
        assert written.POINTS == tool.POINTS
        assert written.QUANTILES == {"WORD": tool.quantiles([float(v) for v in range(80, 100)])}


# --- fit_ink ----------------------------------------------------------------------------------------------------

def test_fit_ink_reports_each_specimen_font(story, monkeypatch, capsys):
    """Heights of letters are fitted font by font."""
    story.given("a specimen page of each font, and real Textract's answer for it")
    with story.when("the script is run"):
        tool, code, lines = run(monkeypatch, capsys, "fit_ink")
    with story.then("there are two lines per font"):
        assert code == 0 and len(lines) == 2 * len(tool.FONTS)
    with story.then("words are matched, boxes overlap, and tall letters are taller than small ones"):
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


def test_fit_ink_glyph_classes_and_box_overlap(story):
    """Letters are sorted by how high and how low they reach."""
    story.given("words with tall, small and hanging letters, and boxes that overlap fully, by half and not at all")
    tool = importlib.import_module("fit_ink")
    box = {"Left": 0.1, "Top": 0.1, "Width": 0.2, "Height": 0.1}
    with story.when("the words are classed and the overlaps measured"):
        got = {word: tool.classes(word) for word in ("Able", "ace", "in", "tea", "...", "page", "a,", "été")}
        overlaps = [tool.iou(box, other) for other in (box, dict(box, Left=0.2), dict(box, Left=0.5))]
        empty = tool.iou(dict(box, Width=0), dict(box, Width=0))
    with story.then("each word has the class of its tallest and lowest letter"):
        assert got["été"][0] == 0                                # accented letters count as tall
        del got["été"]
        assert got == {"Able": (0, 0), "ace": (3, 0), "in": (1, 0), "tea": (2, 0), "...": (4, 0), "page": (3, 2), "a,": (3, 1)}
    with story.then("the overlap of two boxes is between 0 and 1"):
        assert overlaps == [pytest.approx(1.0), pytest.approx(1 / 3), 0.0] and empty == 0.0


# --- forms_report -----------------------------------------------------------------------------------------------

def test_forms_report_totals_are_the_sum_of_its_documents(story, monkeypatch, capsys):
    """The totals of the forms report are the sums of its rows."""
    story.given("the PDFs of the forms seed set and real Textract's answers for them")
    with story.when("the report is made with --misses"):
        pytest.importorskip("pdfplumber")
        tool, _, lines = run(monkeypatch, capsys, "forms_report", "--misses")
    with story.then("each document has a row"):
        docs = tool.documents("seed")
        rows = [ln for ln in lines if not ln.startswith((" ", "document", "TOTAL"))]
        assert [ln.split()[0] for ln in rows] == [label for label, _, _ in docs]
        assert all(pdf is not None and pdf.exists() and real for _, pdf, real in docs)
    with story.then("the total counts are sums"):
        total = lines[-1].split()
        assert total[0] == "TOTAL"
        assert int(total[1]) == sum(int(ln.split()[1]) for ln in rows) == sum(
            len(form_pairs(page)) for _, _, real in docs for page in real)
        assert int(total[2]) == sum(int(ln.split()[2]) for ln in rows)
    with story.then("the rates are as measured"):
        recall, precision, value, pair = percents(lines[-1])
        assert recall > 80 and precision > 80 and value > 90 and pair <= recall
    with story.then("misses are listed by kind"):
        notes = collections.Counter(ln.split(":")[0].strip() for ln in lines if ln.startswith("      "))
        assert set(notes) <= {"real only", "sim only", "value"} and notes["real only"] > 0


def test_forms_report_rates(story):
    """Rates are shares, and none without data."""
    story.given("10 real keys, 8 simulated ones, 6 that match and 3 with the same value")
    tool = importlib.import_module("forms_report")
    with story.when("the rates of these counts, and of no counts, are taken"):
        rates = tool.rates(collections.Counter(keys_real=10, keys_sim=8, keys_match=6, values_match=3))
        none = tool.rates(collections.Counter())
    with story.then("counts give the four rates"):
        assert rates == {"key_recall": 0.6, "key_precision": 0.75, "value_given_key": 0.5, "pair_recall": 0.3}
    with story.then("no counts give no rates"):
        assert set(none.values()) == {None}
