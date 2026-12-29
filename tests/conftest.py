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


@pytest.fixture()
def aws_by_http(mockkit, monkeypatch):
    """S3, SNS and STS clients made in the test talk to mockkit's HTTP server, so its stubs answer them (aws_facts.py).
    Textract is not among them: the simulator answers it. One try per call: a stubbed failure needs no retries."""
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in (("AWS_ACCESS_KEY_ID", "testing"), ("AWS_SECRET_ACCESS_KEY", "testing"), ("AWS_MAX_ATTEMPTS", "1"),
                        ("AWS_DEFAULT_REGION", "us-east-1"), ("AWS_REGION", "us-east-1")):
        monkeypatch.setenv(name, value)
    for service in ("S3", "SNS", "STS"):
        monkeypatch.setenv(f"AWS_ENDPOINT_URL_{service}", mockkit.url)
    return mockkit


@pytest.fixture(scope="session")
def expected():
    return json.loads((FIX / "expected.json").read_text())


def pytest_unconfigure(config):
    """docs/stories.md lists the values of the examples, paths among them: without the folder of this computer."""
    page = config.getoption("mockkit_stories", None)
    if page and not hasattr(config, "workerinput") and Path(page).exists():
        text = Path(page).read_text(encoding="utf-8")
        Path(page).write_text(text.replace(f"{Path(__file__).resolve().parents[1]}/", ""), encoding="utf-8")


# the fixtures come from the pytest11 entry point once the package is installed; from a plain checkout, load them
import importlib.metadata as _md  # noqa: E402

PLUGIN_INSTALLED = any(ep.value == "textract_simulator.pytest_plugin" for ep in _md.entry_points(group="pytest11"))
if not PLUGIN_INSTALLED:
    pytest_plugins = ["textract_simulator.pytest_plugin"]
