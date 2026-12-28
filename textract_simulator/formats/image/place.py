"""Boxes found on the straightened page, given on the picture as it came: as real Textract does, a tilted page keeps
its tilted polygons, and a BoundingBox is the upright box around its polygon."""
from __future__ import annotations

import numpy as np

from ...core.emit import _f32


def to_picture(blocks: list, clean) -> None:
    h, w = clean.grey.shape
    width, height = clean.size
    for b in blocks:
        g = b.get("Geometry")
        if not g:
            continue
        box = g["BoundingBox"]
        x0, y0, x1, y1 = box["Left"] * w, box["Top"] * h, (box["Left"] + box["Width"]) * w, (box["Top"] + box["Height"]) * h
        pts = np.array([[x0, y0, 1], [x1, y0, 1], [x1, y1, 1], [x0, y1, 1]], np.float64) @ clean.back.T
        xs, ys = np.clip(pts[:, 0] / pts[:, 2] / width, 0, 1), np.clip(pts[:, 1] / pts[:, 2] / height, 0, 1)
        g["BoundingBox"] = {"Width": _f32(xs.max() - xs.min()), "Height": _f32(ys.max() - ys.min()),
                            "Left": _f32(xs.min()), "Top": _f32(ys.min())}
        g["Polygon"] = [{"X": _f32(x), "Y": _f32(y)} for x, y in zip(xs, ys)]
