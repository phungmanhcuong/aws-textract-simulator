"""SIGNATURES: which strokes on a page are somebody's signature.

A signature is one wide, low scribble: its line turns again and again, unlike the curve of a chart or a logo. Written from
eleven pages with drawn signatures (as strokes, as pictures, scanned, by fax, photographed, and pages without one) that
real Textract read too (tests/fixtures/api/recorded/signatures)."""
from __future__ import annotations

W = (28.0, 320.0)       # points
H = (8.0, 110.0)
PAD = 1.5               # real boxes are this much larger than the ink on each side


def turns(points: list, least: float, axes: tuple = (0, 1)) -> int:
    """How often a line changes its direction left and right (axis 0) or up and down (1) by more than `least`."""
    n = 0
    for axis in axes:
        last, way = None, 0
        for p in points:
            v = p[axis]
            if last is None:
                last = v
            elif way == 0:
                if abs(v - last) > least:
                    way, last = (1 if v > last else -1), v
            elif (v - last) * way > 0:
                last = v
            elif abs(v - last) > least:
                way, last, n = -way, v, n + 1
    return n


def like_a_signature(points: list) -> bool:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    # the line of a chart may turn as often, but it never runs back to the left
    return W[0] <= w <= W[1] and H[0] <= h <= H[1] and w >= 1.1 * h and turns(points, 0.12 * h, (1,)) >= 3 \
        and turns(points, 0.02 * h, (0,)) >= 1


def joined(boxes: list, gap: float = 12.0) -> list:
    """Strokes that lie side by side are one signature: (x0, top, x1, bottom) boxes with their margin."""
    out: list = []
    for b in sorted(boxes):
        near = next((o for o in out if b[0] - o[2] <= gap and min(b[3], o[3]) - max(b[1], o[1]) > 0), None)
        if near:
            near[:] = [min(near[0], b[0]), min(near[1], b[1]), max(near[2], b[2]), max(near[3], b[3])]
        else:
            out.append(list(b))
    return [(b[0] - PAD, b[1] - PAD, b[2] + PAD, b[3] + PAD) for b in out]
