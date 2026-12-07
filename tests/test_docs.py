"""The docs must not drift from the code: links resolve, the README example is the file it shows and prints what the
README says, and generated pages equal what tools/gen_docs.py produces now."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
         *sorted((ROOT / "docs").glob("*.md"))]
sys.path.insert(0, str(ROOT / "tools"))
import gen_docs  # noqa: E402


def anchors(page: Path) -> set:
    heads = set()
    for h in re.findall(r"^#+ (.+)$", page.read_text(), re.M):
        heads.add(re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-"))
    return heads


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_links_and_images_resolve(page):
    text = page.read_text()
    targets = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset|href)="([^"]+)"', text)
    for t in targets:
        if t.startswith(("http://", "https://", "mailto:")):
            continue
        path, _, frag = t.partition("#")
        target = (page.parent / path).resolve() if path else page
        assert target.exists(), f"{page.name}: broken link {t}"
        if frag and target.suffix == ".md":
            assert frag in anchors(target), f"{page.name}: no anchor #{frag} in {target.name}"


def test_readme_example_is_the_file_and_prints_what_the_readme_shows():
    text = (ROOT / "README.md").read_text()
    (ref, code), = re.findall(r"<!-- file: ([^ ]+) -->\n```python\n(.*?)\n```", text, re.S)
    assert code == (ROOT / ref).read_text().rstrip(), ref
    (ref, shown), = re.findall(r"<!-- output: ([^ ]+) -->\n```text\n(.*?)\n```", text, re.S)
    run = subprocess.run([sys.executable, str(ROOT / ref)], capture_output=True, text=True, cwd=ROOT)
    assert run.returncode == 0, run.stderr[-2000:]
    assert run.stdout.rstrip() == shown


def test_readme_short_calls_run():
    """The one-line calls the README lists, on the fixture documents."""
    from textract_simulator import analyze_document, detect_document_text, paginate
    docx = ROOT / "examples" / "invoice.docx"
    resp = analyze_document(docx, response="sync")
    assert all("Page" not in b for b in resp["Blocks"]) and "JobStatus" not in resp
    assert {b["BlockType"] for b in analyze_document(docx, ["TABLES"])["Blocks"]} >= {"TABLE", "CELL"}
    assert {b["BlockType"] for b in detect_document_text(docx)["Blocks"]} == {"PAGE", "LINE", "WORD"}
    assert paginate(analyze_document(docx))[-1].get("NextToken") is None


def test_reference_lists_the_block_types_the_simulator_emits():
    pytest.importorskip("pdfplumber")
    from textract_simulator import analyze_document
    listed = set(re.findall(r"`([A-Z_]{4,})`", (ROOT / "docs" / "reference.md").read_text()))
    seen = set()
    docs = sorted((ROOT / "tests/fixtures/docx/documents").glob("*.docx"))
    docs += sorted((ROOT / "benchmarks/docx_vs_pdf_textract/round12/pdf").glob("*.pdf"))
    for d in docs:
        seen |= {b["BlockType"] for b in analyze_document(d)["Blocks"]}
    assert seen <= listed, f"emitted but not in docs/reference.md: {sorted(seen - listed)}"


def test_limits_page_matches_the_refusals():
    from textract_simulator import UnsupportedFormatError, analyze_document
    for feature in ("QUERIES", "SIGNATURES"):
        with pytest.raises(ValueError):
            analyze_document(ROOT / "examples" / "invoice.docx", [feature])
    with pytest.raises(UnsupportedFormatError):
        analyze_document(b"\x89PNG\r\n\x1a\n", filename="scan.png")


@pytest.mark.parametrize("path", list(gen_docs.outputs()), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_generated_docs_are_up_to_date(path):
    assert path.read_text() == gen_docs.outputs()[path], f"run: python tools/gen_docs.py ({path.name})"


def test_readme_numbers_are_the_measured_ones():
    import json
    d = json.loads(gen_docs.DATA.read_text())
    text = (ROOT / "README.md").read_text()
    assert f"{d['pdf']['documents']} PDFs / {d['pdf']['pages']} pages" in text
    assert f"{d['docx']['documents']} documents / {d['docx']['pages']} pages" in text


GUIDES = ["docs/getting-started.md", "docs/testing.md", "docs/migrating.md"]


@pytest.mark.parametrize("page", GUIDES)
def test_every_python_block_runs(page, tmp_path, monkeypatch):
    """Blocks of one page share a namespace, in order, run from the repository root; a block that defines test_
    functions is run by pytest with the package's fixtures."""
    import importlib.util
    import os
    pytest.importorskip("boto3")
    monkeypatch.chdir(ROOT)
    shared: dict = {}
    for i, code in enumerate(re.findall(r"^```python\n(.*?)\n```", (ROOT / page).read_text(), re.S | re.M)):
        if "textractor" in code and importlib.util.find_spec("textractor") is None:
            continue
        if re.search(r"^def test_", code, re.M):
            path = tmp_path / f"test_block_{i}.py"
            path.write_text(code + "\n")
            from conftest import PLUGIN_INSTALLED
            plugin = [] if PLUGIN_INSTALLED else ["-p", "textract_simulator.pytest_plugin"]
            run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *plugin, str(path)],
                                 capture_output=True, text=True, cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)})
            assert run.returncode == 0, f"{page} block {i}:\n{run.stdout[-1500:]}"
            continue
        exec(compile(code, f"{page}#block{i}", "exec"), shared)
