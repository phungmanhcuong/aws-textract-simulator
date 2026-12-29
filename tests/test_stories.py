"""How the tests of this repository are written: each one is a mockkit story, and AWS services other than Textract are
answered by mockkit stubs.

Written as stories (mockkit): Given / When / Then."""
import ast
from pathlib import Path

import pytest
from mockkit.story import feature

pytestmark = feature("The tests themselves")
FILES = sorted(Path(__file__).parent.glob("test_*.py"))
AWS_CALLS = {"get_object", "put_object", "head_object", "list_objects_v2", "delete_object", "publish", "get_caller_identity"}


def problems(source: str) -> list:
    """What a test file does without mockkit: tests that lack a step, and stand-ins for AWS clients made by hand."""
    out, tree = [], ast.parse(source)
    if 'feature("' not in source:
        out.append("no feature")
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            steps = {n.func.attr for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and isinstance(n.func.value, ast.Name) and n.func.value.id == "story"}
            out += [f"{node.name}: no {step}" for step in ("given", "when", "then") if step not in steps]
            out += [] if ast.get_docstring(node) else [f"{node.name}: no title"]
        elif isinstance(node, ast.ClassDef):
            out += [f"{node.name}: a hand-made AWS client" for f in node.body if isinstance(f, ast.FunctionDef) and f.name in AWS_CALLS]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = {getattr(node, "module", None), *(a.name for a in node.names)}
            out += [f"imports {n}" for n in sorted(names & {"botocore.stub", "unittest.mock", "moto"})]
    return out


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.name)
def test_every_test_is_a_story(story, file):
    """Every test says what is given, what happens and what a user can rely on."""
    story.given(f"the tests in {file.name}")
    found = story.when("they are read", problems, file.read_text(encoding="utf-8"))
    with story.then("each has a title, Given, When and Then, and no AWS client is made by hand"):
        assert found.value == []


@pytest.mark.parametrize("source, problem", [
    ('feature("x")\ndef test_a(story):\n    """A."""\n    story.given("a")\n    story.then("c")', "test_a: no when"),
    ('feature("x")\ndef test_a(story):\n    story.given("a"); story.when("b"); story.then("c")', "test_a: no title"),
    ('feature("x")\ndef helper():\n    class S3:\n        def get_object(self): pass', "S3: a hand-made AWS client"),
    ('feature("x")\nfrom botocore.stub import Stubber', "imports botocore.stub"),
    ("x = 1", "no feature"),
], ids=["a step is missing", "no title", "a fake S3 client", "botocore's Stubber", "no feature"])
def test_the_check_notices_a_test_that_is_none(story, source, problem):
    """The check above can fail."""
    story.given("a test file with one mistake")
    found = story.when("it is read", problems, source)
    with story.then(f"the mistake is named: {problem}"):
        assert found.value == [problem]
