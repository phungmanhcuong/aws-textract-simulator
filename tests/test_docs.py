"""The docs must not drift from the code: links resolve, the README example is the file it shows and prints what the
README says, and generated pages equal what tools/gen_docs.py produces now.

Written as stories (mockkit): Given / When / Then."""
import re
import subprocess
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
         *sorted((ROOT / "docs").glob("*.md"))]
sys.path.insert(0, str(ROOT / "tools"))
import gen_docs  # noqa: E402

pytestmark = feature("Documentation")


def anchors(page: Path) -> set:
    heads = set()
    for h in re.findall(r"^#+ (.+)$", page.read_text(), re.M):
        heads.add(re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-"))
    return heads


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_links_and_images_resolve(story, page):
    """Every link and image of a page leads somewhere."""
    story.given(f"the links and images of {page.name}")
    text = page.read_text()
    targets = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset|href)="([^"]+)"', text)
    broken = []
    with story.when("each that leads into the repository is followed"):
        for t in targets:
            if t.startswith(("http://", "https://", "mailto:")):
                continue
            path, _, frag = t.partition("#")
            target = (page.parent / path).resolve() if path else page
            if not target.exists():
                broken.append(f"broken link {t}")
            elif frag and target.suffix == ".md" and frag not in anchors(target):
                broken.append(f"no anchor #{frag} in {target.name}")
    with story.then("each names a file, and a heading that exists"):
        assert broken == [], page.name


def test_readme_example_is_the_file_and_prints_what_the_readme_shows(story):
    """A reader who copies the README example gets the output the README shows."""
    story.given("the README")
    text = (ROOT / "README.md").read_text()
    with story.then("its example is the file it names"):
        (ref, code), = re.findall(r"<!-- file: ([^ ]+) -->\n```python\n(.*?)\n```", text, re.S)
        assert code == (ROOT / ref).read_text().rstrip(), ref
    with story.when("the file is run"):
        (ref, shown), = re.findall(r"<!-- output: ([^ ]+) -->\n```text\n(.*?)\n```", text, re.S)
        run = subprocess.run([sys.executable, str(ROOT / ref)], capture_output=True, text=True, cwd=ROOT)
    with story.then("it prints what the README shows"):
        assert run.returncode == 0, run.stderr[-2000:]
        assert run.stdout.rstrip() == shown


def test_readme_short_calls_run(story):
    """The one-line calls the README lists, on the fixture documents."""
    story.given("an invoice")
    from textract_simulator import analyze_document, detect_document_text, paginate
    docx = ROOT / "examples" / "invoice.docx"
    with story.when("each call of the README is made"):
        resp = analyze_document(docx, response="sync")
        tables, text = analyze_document(docx, ["TABLES"]), detect_document_text(docx)
        last = paginate(analyze_document(docx))[-1]
    with story.then("a direct answer has no job fields"):
        assert all("Page" not in b for b in resp["Blocks"]) and "JobStatus" not in resp
    with story.then("features and DetectDocumentText give their blocks"):
        assert {b["BlockType"] for b in tables["Blocks"]} >= {"TABLE", "CELL"}
        assert {b["BlockType"] for b in text["Blocks"]} == {"PAGE", "LINE", "WORD"}
    with story.then("the last page has no token"):
        assert last.get("NextToken") is None


def test_reference_lists_the_block_types_the_simulator_emits(story):
    """The reference names every kind of block a reader will meet."""
    story.given("the block types in docs/reference.md")
    pytest.importorskip("pdfplumber")
    from textract_simulator import analyze_document
    listed = set(re.findall(r"`([A-Z_]{4,})`", (ROOT / "docs" / "reference.md").read_text()))
    with story.when("many documents are analysed"):
        seen = set()
        docs = sorted((ROOT / "tests/fixtures/docx/documents").glob("*.docx"))
        docs += sorted((ROOT / "benchmarks/docx_vs_pdf_textract/round12/pdf").glob("*.pdf"))
        for d in docs:
            seen |= {b["BlockType"] for b in analyze_document(d)["Blocks"]}
    with story.then("no other type comes out"):
        assert seen <= listed, f"emitted but not in docs/reference.md: {sorted(seen - listed)}"


def test_limits_page_matches_the_refusals(story):
    """What the limits page calls missing is refused."""
    story.given("an invoice and a damaged image")
    from textract_simulator import UnsupportedFormatError, analyze_document
    asked = story.when("QUERIES is asked for without a question", analyze_document, ROOT / "examples" / "invoice.docx", ["QUERIES"])
    with story.then("it is refused"):
        assert asked.raised(ValueError, match="queries must be given together with")
    asked = story.when("the image is analysed", analyze_document, b"\x89PNG\r\n\x1a\n", filename="scan.png")
    with story.then("it is refused"):
        assert asked.raised(UnsupportedFormatError)


@pytest.mark.parametrize("path", list(gen_docs.outputs()), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_generated_docs_are_up_to_date(story, path):
    """A generated page shows the current numbers."""
    story.given(f"the generated file {path.name}")
    with story.when("tools/gen_docs.py makes it again"):
        now = gen_docs.outputs()[path]
    with story.then("it is the same"):
        assert path.read_text() == now, f"run: python tools/gen_docs.py ({path.name})"


def test_readme_numbers_are_the_measured_ones(story):
    """The README counts the documents that were measured."""
    story.given("the measured data")
    import json
    d = json.loads(gen_docs.DATA.read_text())
    with story.when("the README is read"):
        text = (ROOT / "README.md").read_text()
    with story.then("the numbers of documents and pages are in it"):
        documents, pages = (d["pdf"][k] + d["pdf_later"][k] for k in ("documents", "pages"))
        assert text.count(f"{documents} PDFs / {pages} pages") == 2                # in the highlights and the formats
        recorded = [json.loads(p.read_text()) for p in (ROOT / "tests/fixtures/api/recorded").glob("*.json")]
        assert f"{sum(not name.startswith('_') for calls in recorded for name in calls)} recorded API calls" in text
        assert f"{d['docx']['documents']} documents / {d['docx']['pages']} pages" in text


GUIDES = ["docs/getting-started.md", "docs/testing.md", "docs/migrating.md"]


@pytest.mark.parametrize("page", GUIDES)
def test_every_python_block_runs(story, page, tmp_path, monkeypatch):
    """Every Python example in a guide works as copied."""
    story.given(f"the Python blocks of {page}, which share their names as on the page")
    import importlib.util
    import os
    pytest.importorskip("boto3")
    monkeypatch.chdir(ROOT)
    shared: dict = {}
    failed, ran = [], 0
    with story.when("they run in order, test blocks with pytest"):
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
                failed += [f"{page} block {i}:\n{run.stdout[-1500:]}"] if run.returncode else []
            else:
                exec(compile(code, f"{page}#block{i}", "exec"), shared)
            ran += 1
    with story.then("every one works"):
        assert failed == [] and ran


def test_no_document_shows_a_folder_of_somebodys_computer(story):
    """Generated pages must not hold absolute paths of the computer that made them."""
    pages = [p for p in ROOT.rglob("*.md") if not {".git", ".venv", "node_modules"} & set(p.parts)]
    story.given(f"the {len(pages)} documents of the repository")
    with story.when("paths into a home or temporary folder are looked for"):
        found = [str(p.relative_to(ROOT)) for p in pages if re.search(r"/(?:Users|home)/\w+/|/private/tmp|/var/folders", p.read_text(encoding="utf-8"))]
    with story.then("there are none"):
        assert found == [] and len(pages) > 10
