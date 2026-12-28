"""Handwritten scribbles in a picture: connected ink that turns again and again and is no print."""
from __future__ import annotations

import cv2
import numpy as np

from ...core.signatures import H, W, turns


def scribbles(grey: np.ndarray, scale: float, print_boxes: list = (), rules=None) -> list:
    """(x0, top, x1, bottom) in points of every signature-like stroke. print_boxes: (x0, top, x1, bottom) in pixels of
    words that were read; rules: a mask of ruled lines."""
    level = min(200, max(110, int(cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0]) + 25))
    ink = (grey < level).astype(np.uint8)
    if rules is not None:
        ink[cv2.dilate(rules, np.ones((3, 3), np.uint8)) > 0] = 0
    for x0, y0, x1, y1 in print_boxes:
        ink[max(0, int(y0) - 1):int(y1) + 2, max(0, int(x0) - 1):int(x1) + 2] = 0
    gap = max(3, int(1.2 * scale)) | 1
    n, label, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((gap, gap), np.uint8)))
    out = []
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        if not (W[0] * scale <= w <= W[1] * scale and H[0] * scale <= h <= H[1] * scale and w >= 1.1 * h):
            continue
        part = ((label[y:y + h, x:x + w] == i) & (ink[y:y + h, x:x + w] > 0)).astype(np.uint8)
        fill = float(part.mean())
        if not 0.01 <= fill <= 0.3:             # nothing, or a stamp or logo with filled parts
            continue
        # the middle of the ink per column, and per row: how often it swings
        cols, rows = np.nonzero(part.any(0))[0], np.nonzero(part.any(1))[0]
        top = [(0.0, float(np.argmax(part[:, c]))) for c in cols[::2]]
        low = [(0.0, float(h - np.argmax(part[::-1, c]))) for c in cols[::2]]
        swings = max(turns(top, 0.18 * h), turns(low, 0.18 * h))
        strokes = np.mean([(np.diff(part[r].astype(np.int8)) == 1).sum() + part[r][0] for r in rows[len(rows) // 6:-len(rows) // 6 or None]])
        if swings >= 3 and strokes >= 2.0:
            ys, xs = np.nonzero(part)
            out.append(((x + xs.min()) / scale, (y + ys.min()) / scale, (x + xs.max()) / scale, (y + ys.max()) / scale))
    return out
