"""A small reader for Textract responses (real or simulated), for assertions in tests: lines, words, tables as lists
of rows of text, and form key/value pairs. No dependencies.

    v = view(response)
    assert v.tables[0][0] == ["Item", "Qty", "Price"]
    assert v.forms["Invoice No:"] == "INV-17"
"""
from __future__ import annotations

from dataclasses import dataclass, field


def _children(block: dict, by_id: dict, kind: str = "CHILD") -> list:
    return [by_id[i] for r in block.get("Relationships") or [] if r["Type"] == kind for i in r["Ids"] if i in by_id]


def _text(block: dict, by_id: dict) -> str:
    words = []
    for c in _children(block, by_id):
        if c["BlockType"] == "WORD":
            words.append(c["Text"])
        elif c["BlockType"] == "SELECTION_ELEMENT":
            words.append("[X]" if c.get("SelectionStatus") == "SELECTED" else "[ ]")
    return " ".join(words)


@dataclass
class View:
    blocks: list
    lines: list = field(default_factory=list)      # LINE texts in order
    words: list = field(default_factory=list)      # WORD texts in order
    tables: list = field(default_factory=list)     # each a list of rows, each a list of cell texts (merged cells repeat)
    forms: dict = field(default_factory=dict)      # key text -> value text (FORMS; a repeated key keeps the last)
    form_pairs: list = field(default_factory=list) # every (key text, value text), repeated keys included
    pages: int = 0

    def text(self) -> str:
        return "\n".join(self.lines)


def view(response) -> View:
    """Read a response dict, a list of paged responses (GetDocumentAnalysis pages), or a list of blocks."""
    if isinstance(response, dict):
        blocks = response.get("Blocks") or []
    elif response and isinstance(response[0], dict) and "Blocks" in response[0]:
        blocks = [b for page in response for b in page.get("Blocks") or []]
    else:
        blocks = list(response or [])
    by_id = {b["Id"]: b for b in blocks}
    v = View(blocks)
    v.lines = [b["Text"] for b in blocks if b["BlockType"] == "LINE"]
    v.words = [b["Text"] for b in blocks if b["BlockType"] == "WORD"]
    v.pages = sum(1 for b in blocks if b["BlockType"] == "PAGE")
    for t in (b for b in blocks if b["BlockType"] == "TABLE"):
        cells = [c for c in _children(t, by_id) if c["BlockType"] == "CELL"]
        rows = max((c["RowIndex"] + c.get("RowSpan", 1) - 1 for c in cells), default=0)
        cols = max((c["ColumnIndex"] + c.get("ColumnSpan", 1) - 1 for c in cells), default=0)
        grid = [["" for _ in range(cols)] for _ in range(rows)]
        for c in cells:
            for r in range(c["RowIndex"], c["RowIndex"] + c.get("RowSpan", 1)):
                for k in range(c["ColumnIndex"], c["ColumnIndex"] + c.get("ColumnSpan", 1)):
                    grid[r - 1][k - 1] = _text(c, by_id)
        for m in _children(t, by_id, "MERGED_CELL"):      # Textract's merged cells: one text over the whole span
            text = " ".join(x for x in (_text(c, by_id) for c in _children(m, by_id)) if x)
            for r in range(m["RowIndex"], m["RowIndex"] + m.get("RowSpan", 1)):
                for k in range(m["ColumnIndex"], m["ColumnIndex"] + m.get("ColumnSpan", 1)):
                    if r - 1 < len(grid) and k - 1 < len(grid[0]):
                        grid[r - 1][k - 1] = text
        v.tables.append(grid)
    for key in (b for b in blocks if b["BlockType"] == "KEY_VALUE_SET" and "KEY" in (b.get("EntityTypes") or [])):
        values = _children(key, by_id, "VALUE")
        pair = (_text(key, by_id), " ".join(_text(x, by_id) for x in values))
        v.form_pairs.append(pair)
        v.forms[pair[0]] = pair[1]
    return v
