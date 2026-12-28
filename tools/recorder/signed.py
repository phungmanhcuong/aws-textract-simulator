"""Small invented contracts with drawn signatures: as strokes in the PDF, as pasted pictures, and scanned.
SIGNED[name]() -> (PDF bytes, boxes of the signatures as shares of the page: left, top, width, height)."""
from __future__ import annotations

import io
import math
import random

W, H = 612, 792


def _stroke(seed: int, x: float, y: float, w: float, h: float) -> list:
    """Points of a signature-like line in a box (x, y: its top left, from the top of the page)."""
    r = random.Random(seed)
    n, pts, phase = 90, [], [r.uniform(0, 6) for _ in range(4)]
    for i in range(n):
        t = i / (n - 1)
        lift = 0.5 + 0.30 * math.sin(phase[0] + 17 * t) + 0.18 * math.sin(phase[1] + 31 * t) * (1 - 0.6 * t)
        back = 0.045 * math.sin(phase[2] + 38 * t)
        pts.append((x + w * min(max(t + back, 0), 1), y + h * min(max(lift, 0), 1)))
    return pts


def _contract(c, title: str):
    c.setFont("Helvetica-Bold", 15)
    c.drawString(72, H - 72, title)
    c.setFont("Helvetica", 10.5)
    for i, t in enumerate(("This agreement is made on 4 May 2026 between Harbor Lane Bakery and Fen Mill Ltd.",
                           "The parties agree on the weekly delivery of flour for a term of twelve months.",
                           "Either party may end the agreement in writing with a notice of thirty days.")):
        c.drawString(72, H - 110 - 16 * i, t)


def _line(c, x: float, y: float, label: str, name: str):
    c.line(x, H - y, x + 190, H - y)
    c.drawString(x, H - y - 14, label)
    c.drawString(x, H - y - 28, name)


def _draw(c, pts: list, width: float = 1.3):
    p = c.beginPath()
    p.moveTo(pts[0][0], H - pts[0][1])
    for i in range(1, len(pts) - 2, 3):
        p.curveTo(pts[i][0], H - pts[i][1], pts[i + 1][0], H - pts[i + 1][1], pts[i + 2][0], H - pts[i + 2][1])
    c.setLineWidth(width)
    c.drawPath(p, stroke=1, fill=0)
    c.setLineWidth(1)


def _box(pts: list) -> tuple:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs) / W, min(ys) / H, (max(xs) - min(xs)) / W, (max(ys) - min(ys)) / H


def _pdf(draw) -> tuple:
    from reportlab.pdfgen import canvas
    buf, boxes = io.BytesIO(), []
    c = canvas.Canvas(buf, pagesize=(W, H), invariant=1)
    draw(c, boxes)
    c.save()
    return buf.getvalue(), boxes


def _two(as_picture: bool, only_first: bool = False, blue: bool = False):
    def draw(c, boxes):
        _contract(c, "Supply agreement")
        for k, (x, who) in enumerate(((72, "Ida Moreau, Harbor Lane Bakery"), (340, "Tom Ashby, Fen Mill Ltd."))):
            _line(c, x, 420, "Signature", who)
            if k and only_first:
                continue
            pts = _stroke(5 + k, x + 12, 378, 130, 38)
            if blue:
                c.setStrokeColorRGB(0.1, 0.15, 0.6)
            if as_picture:
                from PIL import Image, ImageDraw
                from reportlab.lib.utils import ImageReader
                im = Image.new("RGB", (600, 180), "white")
                ImageDraw.Draw(im).line([((px - x - 12) * 4.4 + 10, (py - 378) * 4.2 + 8) for px, py in pts], fill=(20, 20, 60), width=6)
                c.drawImage(ImageReader(im), x + 10, H - 418, 137, 41)
            else:
                _draw(c, pts)
            c.setStrokeColorRGB(0, 0, 0)
            boxes.append(_box(pts))
    return _pdf(draw)


def _letter():
    def draw(c, boxes):
        c.setFont("Helvetica", 11)
        for i, t in enumerate(("Dear Ms Moreau,", "", "thank you for your order of 4 May 2026. We will deliver it on Friday morning.", "",
                               "Kind regards,", "", "", "", "Tom Ashby", "Fen Mill Ltd.")):
            c.drawString(72, H - 100 - 18 * i, t)
        pts = _stroke(11, 74, 188, 110, 40)
        _draw(c, pts, 1.6)
        boxes.append(_box(pts))
    return _pdf(draw)


def _chart():
    """Curves that are no signature: a line chart and a logo."""
    def draw(c, boxes):
        c.setFont("Helvetica-Bold", 14)
        c.drawString(72, H - 72, "Deliveries per week")
        c.line(72, H - 300, 72, H - 120)
        c.line(72, H - 300, 420, H - 300)
        _draw(c, [(80 + 3.6 * i, 230 + 40 * math.sin(i / 9) - i / 3) for i in range(91)])
        c.circle(480, H - 80, 22)
        c.setFont("Helvetica", 10)
        c.drawString(72, H - 330, "The number of deliveries rose from week 12 on.")
    return _pdf(draw)


def _scanned(make, quality: str):
    def run():
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks/scans"))
        from qualities import scan
        data, boxes = make()
        return scan(data, 0, quality), boxes
    return run


SIGNED = {
    "strokes": lambda: _two(False), "one_missing": lambda: _two(False, only_first=True), "blue": lambda: _two(False, blue=True),
    "pictures": lambda: _two(True), "letter": _letter, "chart": _chart, "unsigned": lambda: _unsigned(),
    "strokes_scan": _scanned(lambda: _two(False), "dpi_150"), "pictures_fax": _scanned(lambda: _two(True), "fax"),
    "letter_photo": _scanned(_letter, "photo"), "unsigned_scan": _scanned(lambda: _unsigned(), "dirty"),
}


def _unsigned():
    def draw(c, boxes):
        _contract(c, "Supply agreement")
        _line(c, 72, 420, "Signature", "Ida Moreau, Harbor Lane Bakery")
        _line(c, 340, 420, "Signature", "Tom Ashby, Fen Mill Ltd.")
    return _pdf(draw)
