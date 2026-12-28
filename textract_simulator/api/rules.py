"""The parameter rules of Textract's own API description (longest text, pattern, allowed values), which botocore holds
but does not check: a request that breaks one is refused by the service."""
from __future__ import annotations

import functools
import re

_CLASSES = {r"\p{L}": r"[^\W\d_]", r"\p{Z}": r"[ \u00a0\u2028\u2029]", r"\p{N}": r"\d"}


@functools.lru_cache(maxsize=None)
def _pattern(text: str):
    """A pattern of the API description as Python reads it. Inside [...] a \\p class becomes the ranges it stands for."""
    text = text.replace(r"[\p{L}\p{Z}\p{N}_.:/=+\-@]", r"(?:[\w \u00a0.:/=+\-@])").replace("0-9-_", r"0-9\-_")
    for name, meaning in _CLASSES.items():
        text = text.replace(name, meaning)
    return re.compile(text)


def broken(shape, value, path: str = "") -> str:
    """The first parameter that breaks a rule ("Queries.Text"), or ""."""
    kind = shape.type_name
    if kind == "structure":
        for name, item in (value or {}).items():
            if name in shape.members and item is not None:
                bad = broken(shape.members[name], item, f"{path}.{name}" if path else name)
                if bad:
                    return bad
        return ""
    meta = shape.metadata
    if kind == "map":
        for key, item in value.items():
            if broken(shape.key, key) or broken(shape.value, item):
                return path
        return ""
    if kind == "list":
        if "max" in meta and len(value) > meta["max"]:
            return path
        return next((b for b in (broken(shape.member, item, path) for item in value) if b), "")
    if kind == "string":
        text = str(value)
        if "max" in meta and len(text) > meta["max"] or "min" in meta and len(text) < meta["min"]:
            return path
        if getattr(shape, "enum", None) and text not in shape.enum:
            return path
        if "pattern" in meta and not _pattern(meta["pattern"]).fullmatch(text):
            return path
    if kind == "blob" and isinstance(value, (bytes, bytearray)):
        if not meta.get("min", 0) <= len(value) <= meta.get("max", len(value)):
            return path
    return ""
