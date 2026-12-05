"""Per-block Confidence like real Textract's: each block type has its own distribution (WORD and LINE close to 100,
CELL around 93, checkboxes and merged cells spread widely). The model is the quantiles in confidence_data.py; a block's
value is drawn from its type's quantile curve with a number derived from the block's Id, so a document always gets the
same values. A KEY and its VALUE share one value, as in real responses (426 of 426 pairs)."""
from __future__ import annotations

import hashlib
import struct

from .confidence_data import POINTS, QUANTILES


def _draw(kind: str, block_id: str) -> float:
    curve = QUANTILES.get(kind) or QUANTILES["LAYOUT_TEXT"]
    u = int.from_bytes(hashlib.sha256(block_id.encode()).digest()[:8], "big") / 2 ** 64 * 100
    for (p0, v0), (p1, v1) in zip(zip(POINTS, curve), zip(POINTS[1:], curve[1:])):
        if u <= p1:
            v = v0 + (v1 - v0) * (u - p0) / (p1 - p0)
            return struct.unpack("f", struct.pack("f", v))[0]
    return float(curve[-1])


def realistic(response: dict, placeholder: float) -> dict:
    """Replace the placeholder Confidence of every simulated block (blocks spliced in from an OCR function keep
    theirs)."""
    blocks = {b["Id"]: b for b in response["Blocks"]}
    for b in response["Blocks"]:
        if b.get("Confidence") != placeholder:
            continue
        if b["BlockType"] == "KEY_VALUE_SET" and b.get("EntityTypes") == ["VALUE"]:
            continue
        b["Confidence"] = _draw(b["BlockType"], b["Id"])
        if b["BlockType"] == "KEY_VALUE_SET":
            for rel in b.get("Relationships") or []:
                if rel["Type"] == "VALUE":
                    for i in rel["Ids"]:
                        if i in blocks:
                            blocks[i]["Confidence"] = b["Confidence"]
    return response
