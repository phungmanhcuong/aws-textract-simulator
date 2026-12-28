import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))   # tests can import helpers from this folder

FIX = Path(__file__).resolve().parent / "fixtures" / "docx"
DOCS = sorted(p.stem for p in (FIX / "documents").glob("*.docx"))


def doc_path(name: str) -> Path:
    return FIX / "documents" / f"{name}.docx"


def real_sync_files(name: str) -> list:
    files = [p for p in (FIX / "real" / "sync").glob(f"{name}.p*.json") if re.search(r"\.p\d+\.json$", p.name)]
    return sorted(files, key=lambda p: int(re.search(r"\.p(\d+)\.json$", p.name).group(1)))


def real_responses() -> list:
    out = [json.loads(p.read_text()) for p in (FIX / "real" / "sync").glob("*.json")]
    out += [json.loads(p.read_text()) for p in (FIX / "real" / "async").glob("*.json")]
    return out


@pytest.fixture(scope="session")
def field_orders():
    from textract_simulator.evaluation import key_orders
    return key_orders(real_responses())


@pytest.fixture()
def no_ocr(monkeypatch):
    """A machine without the [ocr] extra."""
    monkeypatch.setattr("textract_simulator.formats.image.available", lambda: False)


@pytest.fixture(scope="session")
def expected():
    return json.loads((FIX / "expected.json").read_text())

# the fixtures come from the pytest11 entry point once the package is installed; from a plain checkout, load them
import importlib.metadata as _md  # noqa: E402

PLUGIN_INSTALLED = any(ep.value == "textract_simulator.pytest_plugin" for ep in _md.entry_points(group="pytest11"))
if not PLUGIN_INSTALLED:
    pytest_plugins = ["textract_simulator.pytest_plugin"]
