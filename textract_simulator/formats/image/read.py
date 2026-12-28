"""Read the picture of a page into the PdfPage a PDF with a text layer gives: words with size and weight, rulings,
shading and checkboxes, in points. The layout rules of formats/pdf then work on scans unchanged."""
from __future__ import annotations

import functools
import math
import os
import re
import statistics
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ...core.fonts import _char_w, _Font
from ...core.signatures import joined
from ..pdf.reader import Checkbox, Fill, PdfPage, PdfWord, Seg
from .clean import Clean, load, quarter_turn, straighten
from .strokes import scribbles

_LOCK = threading.Lock()


@functools.lru_cache(maxsize=1)
def _engine():
    """RapidOCR with the models that come with it (Apache-2.0; nothing is downloaded or sent)."""
    from rapidocr import RapidOCR
    engine = RapidOCR(params={"Global.log_level": "error", "Global.max_side_len": 4000, "Global.text_score": 0.0,
                              "Det.limit_side_len": 1600, "Det.limit_type": "max", "Det.box_thresh": 0.4,
                              "Rec.rec_batch_num": 8,
                              # all processor cores, unless several of these run side by side
                              "EngineConfig.onnxruntime.intra_op_num_threads": int(os.environ.get("TEXTRACT_SIMULATOR_THREADS", -1))})
    engine(np.full((48, 160, 3), 255, np.uint8), use_det=False, use_cls=False, use_rec=True)    # loads the recogniser
    return engine


def _models() -> Path:
    import rapidocr
    return Path(rapidocr.__file__).parent / "models"


SECOND = "PP-OCRv6_rec_medium.onnx"


def second_model() -> bool:
    """The larger recognition model is there (textract-simulator --get-ocr-model fetches it)."""
    return os.environ.get("TEXTRACT_SIMULATOR_SECOND_MODEL", "1") != "0" and (_models() / SECOND).is_file()


@functools.lru_cache(maxsize=1)
def _expert():
    """The larger model (76 MB), asked again about lines the first one is not sure of."""
    from rapidocr import ModelType, RapidOCR
    engine = RapidOCR(params={"Global.log_level": "error", "Global.text_score": 0.0, "Rec.model_type": ModelType.MEDIUM,
                              "Rec.rec_batch_num": 6,
                              "EngineConfig.onnxruntime.intra_op_num_threads": int(os.environ.get("TEXTRACT_SIMULATOR_THREADS", -1))})
    engine(np.full((48, 160, 3), 255, np.uint8), use_det=False, use_cls=False, use_rec=True)
    return engine


def _detect(grey: np.ndarray) -> np.ndarray:
    """Quadrilaterals (n, 4, 2) of lines of text."""
    with _LOCK:
        out = _engine()(cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR), use_det=True, use_cls=False, use_rec=False)
    return np.asarray(out.boxes, np.float32) if out.boxes is not None else np.zeros((0, 4, 2), np.float32)


@dataclass
class Read:
    text: str
    score: float
    chars: list             # (character, score, centre x in the crop as a share of its width)


def _recognise(crops: list, expert: bool = False) -> list:
    """The text of each crop (one line each), with the place of every character."""
    from rapidocr.ch_ppocr_rec.typings import TextRecInput
    if not crops:
        return []
    with _LOCK:
        out = (_expert() if expert else _engine()).text_rec(TextRecInput(img=[cv2.cvtColor(c, cv2.COLOR_GRAY2BGR) for c in crops], return_word_box=True))
    reads = []
    for i, text in enumerate(out.txts or ()):
        chars: list = []
        info = out.word_results[i]
        total = max(float(info.line_txt_len or 1), 1.0)
        for word, cols, conf in zip(info.words or [], info.word_cols or [], _confs(info)):
            for ch, col, p in zip(word, cols, conf):
                chars.append((ch, p, (col + 0.5) / total))
        # an accent the engine is not sure of is dirt over the letter
        plain = {ch: b for ch, p, _ in chars if ord(ch) > 0xBF and p < 0.97 and (b := unicodedata.normalize("NFD", ch)[0]).isascii()}
        if plain:
            chars = [(plain.get(ch, ch) if p < 0.97 else ch, p, at) for ch, p, at in chars]
            text = "".join(plain.get(ch, ch) for ch in text)
        reads.append(Read(text or "", float(out.scores[i]), chars))
    return reads


def _confs(info) -> list:
    confs, out, at = list(getattr(info, "confs", None) or []), [], 0
    for word in info.words or []:
        out.append(confs[at:at + len(word)] if len(confs) >= at + len(word) else [1.0] * len(word))
        at += len(word)
    return out


def _upright(c: Clean) -> Clean:
    """Turn the page so that its text runs left to right: sideways when most lines are taller than wide, upside down
    when the lines read better the other way round; then level."""
    quads = _detect(c.grey)
    if not len(quads):
        return c
    wide = np.linalg.norm(quads[:, 1] - quads[:, 0], axis=1)
    high = np.linalg.norm(quads[:, 3] - quads[:, 0], axis=1)
    upright_boxes = np.ptp(quads[:, :, 0], axis=1) >= np.ptp(quads[:, :, 1], axis=1)
    weight = np.maximum(wide, high)
    if weight[~upright_boxes].sum() > 1.2 * weight[upright_boxes].sum():
        c = quarter_turn(c, 1)
        quads = _detect(c.grey)
    long = sorted((q for q in quads), key=lambda q: -np.linalg.norm(q[1] - q[0]))[:12]
    crops = [_crop(c.grey, q) for q in long]
    crops = [k for k in crops if k is not None]
    if crops:
        ahead = sum(r.score * len(r.text) for r in _recognise(crops))
        back = sum(r.score * len(r.text) for r in _recognise([np.ascontiguousarray(np.rot90(k, 2)) for k in crops]))
        if back > 1.1 * ahead:
            c = quarter_turn(c, 2)
            quads = _detect(c.grey)
    return straighten(c, _tilt(quads))


def _one_sided(c: Clean) -> Clean:
    """Without the print of the sheet's other side: faint lines that read better as a mirror image are not of this
    page. Everything as light as they are becomes paper."""
    quads = _detect(c.grey)
    crops = [k for q in quads if (k := _crop(c.grey, q)) is not None and k.shape[1] > 2 * k.shape[0]]
    inks = [float(np.percentile(k, 4)) for k in crops]
    faint = [(k, i) for k, i in zip(crops, inks) if i > 110]
    if len(faint) < 3 or sum(i < 70 for i in inks) < 3:
        return c
    faint = sorted(faint, key=lambda f: -f[0].shape[1])[:12]
    plain = sum(r.score * len(r.text) for r in _recognise([k for k, _ in faint]))
    mirror = sum(r.score * len(r.text) for r in _recognise([np.ascontiguousarray(k[:, ::-1]) for k, _ in faint]))
    if mirror <= 1.05 * plain:
        return c
    below = max(90.0, float(np.percentile([i for _, i in faint], 10)) - 12)
    c.grey = np.clip(c.grey.astype(np.float32) / below * 255.0, 0, 255).astype(np.uint8)
    return c


def _tilt(quads: np.ndarray) -> float:
    """The angle most lines of text rise by, in degrees (long lines count more)."""
    pairs = []
    for q in quads:
        dx, dy = (q[1] + q[2] - q[0] - q[3]) / 2
        if dx > 60:
            pairs.append((math.degrees(math.atan2(-dy, dx)), dx))
    if not pairs:
        return 0.0
    pairs.sort()
    half, run = sum(w for _, w in pairs) / 2, 0.0
    for angle, w in pairs:
        run += w
        if run >= half:
            return angle
    return 0.0


def _crop(grey: np.ndarray, q: np.ndarray, pad: float = 0.0):
    w = int(round(max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3]))))
    h = int(round(max(np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1]))))
    if w < 4 or h < 4:
        return None
    m = cv2.getPerspectiveTransform(q.astype(np.float32), np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return cv2.warpPerspective(grey, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


# ------------------------------------------------------------------------------------------- rulings, shading, boxes
def _runs(mask: np.ndarray, dark: np.ndarray, horizontal: bool, scale: float, least: float) -> list:
    """Straight pieces of a line mask as (position, start, end) in pixels. A ruling is inked all along and has paper
    beside it; the strokes of a word that happen to line up do not."""
    n, _, stats, centre = cv2.connectedComponentsWithStats(mask, connectivity=8)
    far = int(2.2 * scale)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        thick, long = (h, w) if horizontal else (w, h)
        if long < 0.8 * least * scale or area > 4.6 * scale * long or thick > 4.6 * scale + 0.025 * long:         # a long line may lean a little
            continue
        if horizontal:
            line = dark[y:y + h, x:x + w].max(0)
            beside = [dark[max(0, y - far):max(0, y - 2), x:x + w], dark[y + h + 2:y + h + far, x:x + w]]
        else:
            line = dark[y:y + h, x:x + w].max(1)
            beside = [dark[y:y + h, max(0, x - far):max(0, x - 2)], dark[y:y + h, x + w + 2:x + w + far]]
        busy = max((float(b.mean()) for b in beside if b.size), default=0.0)
        # a fax loses parts of a thin line, but with nothing beside it over a long way it is still one
        faint = long > 45 * scale and busy <= 0.05 and line.mean() >= 0.6
        if faint or line.mean() >= 0.93 and (busy <= 0.12 or long > 60 * scale and busy <= 0.3):
            at, start = (centre[i][1], x) if horizontal else (centre[i][0], y)
            out.append((float(at), int(start), int(start + long), (x, y, w, h)))
    return out


def rulings(grey: np.ndarray, scale: float) -> tuple:
    """(horizontal, vertical) rulings and the mask of their pixels."""
    dark = (grey < 226).astype(np.uint8)
    out, used = [], np.zeros_like(dark)
    for horizontal, least in ((True, 22), (False, 13)):
        n = int(least * scale)
        near = np.ones((3, 1) if horizontal else (1, 3), np.uint8)      # a line one pixel off level stays one line
        bridge = np.ones((1, 3) if horizontal else (3, 1), np.uint8)
        lines = cv2.morphologyEx(cv2.dilate(dark, near), cv2.MORPH_CLOSE, bridge)
        lines = cv2.morphologyEx(lines, cv2.MORPH_OPEN, np.ones((1, n) if horizontal else (n, 1), np.uint8))
        # a line is thin: drop what is filled
        thick = cv2.morphologyEx(lines, cv2.MORPH_OPEN, np.ones((int(4.6 * scale) + 2,) * 2, np.uint8))
        lines = cv2.subtract(lines, cv2.dilate(thick, np.ones((3, 3), np.uint8)))
        runs = _runs(lines, dark, horizontal, scale, least)
        for *_, (x, y, w, h) in runs:
            used[y:y + h, x:x + w] = 1
        out.append([r[:3] for r in runs])
    return out[0], out[1], used


def _extend(runs: list, across: list, grey: np.ndarray, horizontal: bool, scale: float) -> list:
    """Pieces of one faint rule joined and lengthened over the stretch in which the table's other rules lie."""
    out: list = []

    def printed(at: float, a: int, b: int) -> float:
        """How much of a stretch is darker than what lies beside it, however faint the rule is."""
        i, d = int(round(at)), int(1.6 * scale) + 3
        cut = lambda j: grey[max(0, j - 2):j + 3, a:b] if horizontal else grey[a:b, max(0, j - 2):j + 3].T
        line, sides = cut(i), [c for c in (cut(i - d), cut(i + d)) if c.shape[0] >= 3]
        if not line.size or not sides:
            return 0.0
        return float((line.min(0) < np.min([c.min(0) for c in sides], axis=0).astype(int) - 9).mean())

    for at, a, b in sorted(runs, key=lambda r: (round(r[0] / (2.2 * scale)), r[1])):
        old = next((r for r in out if abs(r[0] - at) <= 2.2 * scale and a <= r[2] + 40 * scale
                    and (a <= r[2] + 4 * scale or printed(at, r[2], a) >= 0.65)), None)
        if old:
            weight = (old[2] - old[1], b - a)
            old[0] = (old[0] * weight[0] + at * weight[1]) / max(sum(weight), 1)
            old[1], old[2] = min(old[1], a), max(old[2], b)
        else:
            out.append([at, a, b])
    size = grey.shape[1] if horizontal else grey.shape[0]
    step = int(6 * scale)
    for r in out:
        crossing = [x for x, a, b in across if a - 4 * scale <= r[0] <= b + 4 * scale]
        if len(crossing) < 2:
            continue
        lo, hi = max(0, int(min(crossing))), min(size, int(max(crossing)))
        while r[1] - step >= lo - step and r[1] > lo and printed(r[0], max(lo, r[1] - step), r[1]) >= 0.6:
            r[1] = max(lo, r[1] - step)
        while r[2] < hi and printed(r[0], r[2], min(hi, r[2] + step)) >= 0.6:
            r[2] = min(hi, r[2] + step)
    return [(r[0], r[1], r[2]) for r in out]


def closing_rules(hs: list, vs: list, scale: float) -> list:
    """Three or more vertical rules that end at one height without a horizontal one there: it was lost."""
    out = []
    for end in (1, 2):
        for _, *v in sorted(vs):
            y = v[end - 1]
            same = [o for o in vs if abs(o[end] - y) <= 2.5 * scale]
            a, b = min(o[0] for o in same), max(o[0] for o in same)
            if len(same) >= 3 and b - a > 60 * scale and not any(abs(h[0] - y) <= 5 * scale and min(h[2], b) - max(h[1], a) > 0.2 * (b - a)
                                                                for h in hs + out):
                out.append((float(y), int(a), int(b)))
    return out


def lost_rules(hs: list, vs: list, lines: list) -> list:
    """Horizontal rules a bad scan has lost: between two rules of a table, a row twice as high as the others in which
    two or more columns have separate lines of print at the same heights. (position, start, end) each."""
    if len(hs) < 3 or len(vs) < 3:
        return []
    out = []
    hs = sorted(hs)
    for (y0, a0, b0), (y1, a1, b1) in zip(hs, hs[1:]):
        a, b = max(a0, a1), min(b0, b1)
        xs = sorted(x for x, t, e in vs if a - 8 <= x <= b + 8 and t <= y0 + 8 and e >= y1 - 8)
        if b - a < 100 or len(xs) < 3:
            continue
        columns: list = [[] for _ in xs[1:]]
        for ws, size, base, _ in lines:
            if y0 < base < y1:
                for w in ws:
                    k = next((i for i in range(len(xs) - 1) if xs[i] <= (w[1] + w[2]) / 2 < xs[i + 1]), None)
                    if k is not None:
                        columns[k].append((base, size))
        rows: list = []                             # baselines met in most columns
        for base, size in sorted({(round(v), s) for c in columns for v, s in c}):
            if rows and base - rows[-1][0] < 0.6 * size:
                continue
            hit = sum(any(abs(v - base) < 0.5 * s for v, s in c) for c in columns)
            if hit >= max(2, 0.7 * sum(bool(c) for c in columns)):
                rows.append((base, size))
        gaps = [(p, q) for p, q in zip(rows, rows[1:]) if q[0] - p[0] >= 1.55 * q[1]]
        if len(rows) >= 2 and len(gaps) == len(rows) - 1:       # lines of one cell stand closer
            out += [((p[0] + 0.25 * p[1] + q[0] - 0.8 * q[1]) / 2, a, b) for p, q in gaps]
    return out


def dark_bands(grey: np.ndarray, scale: float) -> tuple:
    """(picture, bands): light print on a dark ground, as in many table headers, is turned into dark print on white.
    A band is (x0, top, x1, bottom) in pixels."""
    dark = (grey < 150).astype(np.uint8)
    k = int(7 * scale) | 1
    # a line of print covers a third of its place, a dark ground with light print on it two thirds and more
    mask = (cv2.boxFilter(dark.astype(np.float32), -1, (2 * k + 1, k)) > 0.52).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, int(8 * scale)), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    out, bands = grey, []
    for x, y, w, h, _ in stats[1:]:
        if w < 14 * scale:
            continue
        # its edges: the rows and columns that are mostly dark, from the middle outwards
        rows = dark[max(0, y - k):y + h + k, x + w // 8:x + w - w // 8].mean(1) > 0.5
        top, end = _around(rows, y + h // 2 - max(0, y - k))
        top, end = top + max(0, y - k), end + max(0, y - k)
        if not 9.5 * scale <= end - top <= 60 * scale:
            continue
        cols = dark[top:end, max(0, x - 2 * k):x + w + 2 * k].mean(0) > 0.4
        cols = cv2.morphologyEx(cols.astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, int(4 * scale)), np.uint8))[0] > 0
        left, right = _around(cols, x + w // 2 - max(0, x - 2 * k))
        left, right = left + max(0, x - 2 * k), right + max(0, x - 2 * k)
        part = grey[top:end, left:right]
        if right - left < 18 * scale or float(np.mean(part < 150)) < 0.55:
            continue
        # the ground goes on around the print; bold print alone has paper there
        rim = max(1, int(1.1 * scale))
        frame = (part[rim:2 * rim + 1], part[-2 * rim - 1:-rim], part[:, rim:2 * rim + 1], part[:, -2 * rim - 1:-rim])
        ground = float(np.median(part))
        if min(float(np.mean(np.abs(f.astype(np.float32) - ground) < 32)) for f in frame) < 0.72:
            continue
        if out is grey:
            out = grey.copy()
        light = max(float(np.percentile(part, 99.5)) - ground, 40)
        out[top:end, left:right] = 255 - np.clip((part.astype(np.float32) - ground) / light * 255, 0, 255)
        bands.append((left, top, right, end))
    return out, bands


def _around(on: np.ndarray, middle: int) -> tuple:
    """The run of true values around a place: (first, last + 1)."""
    if not len(on):
        return 0, 0
    middle = min(max(middle, 0), len(on) - 1)
    a = b = middle
    while a > 0 and on[a - 1]:
        a -= 1
    while b < len(on) and on[b]:
        b += 1
    return a, b


def shading(grey: np.ndarray, scale: float) -> list:
    """Shaded rectangles (table headers, zebra rows): (x0, top, x1, bottom, level) in pixels."""
    k = max(3, int(1.2 * scale)) | 1
    calm = cv2.morphologyEx(grey, cv2.MORPH_CLOSE, np.ones((int(9 * scale) | 1, int(9 * scale) | 1), np.uint8))
    mask = ((calm < 248) & (calm > 60)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((int(7 * scale), int(20 * scale)), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    out = []
    for x, y, w, h, area in stats[1:]:
        if area >= 0.8 * w * h and h >= 8 * scale and w >= 24 * scale:
            level = float(np.median(calm[y + k:y + h - k, x + k:x + w - k])) if h > 2 * k and w > 2 * k else 255.0
            if level < 250:
                out.append((x, y, x + w, y + h, level / 255.0))
    return out


def boxes(grey: np.ndarray, scale: float) -> list:
    """Drawn checkboxes: small squares with four straight sides, as (x0, top, x1, bottom, checked) in pixels."""
    dark = (grey < 170).astype(np.uint8)
    shapes, tree = cv2.findContours(dark * 255, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for i, shape in enumerate(shapes):
        x, y, w, h = cv2.boundingRect(shape)
        if tree[0][i][3] != -1 or not (5.5 * scale <= w <= 16 * scale and 5.5 * scale <= h <= 16 * scale and abs(w - h) <= 0.18 * max(w, h)):
            continue
        cell = dark[y:y + h, x:x + w]
        t = max(2, int(0.16 * w))
        straight = slice(int(0.2 * w), w - int(0.2 * w))        # the corners may be round
        sides = (cell[:t, straight].max(0).mean(), cell[-t:, straight].max(0).mean(),
                 cell[straight, :t].max(1).mean(), cell[straight, -t:].max(1).mean())
        # how far the ink stays away from the four corners: a little for a rounded box, a fifth for a letter O
        ys, xs = np.nonzero(cell)
        away = max(float(np.sqrt(((xs - cx) ** 2 + (ys - cy) ** 2).min())) for cx in (0, w - 1) for cy in (0, h - 1))
        inner = cell[int(0.27 * h):h - int(0.27 * h), int(0.27 * w):w - int(0.27 * w)]
        if min(sides) >= 0.9 and away <= 0.13 * w and inner.size:
            out.append((x, y, x + w, y + h, bool(inner.mean() > 0.09)))         # a tick, a cross, or filled
    return out


# ------------------------------------------------------------------------------------------- words
_LOW = set("gjpqy,;()[]{}|/@Q$_")
_TALL = set("ABCDEFGHIJKLMNOPRSTUVWXYZbdfhklt0123456789&%#!?")
_SMALL = set("acemnorsuvwxz")


def _widths(chars: list) -> list:
    """Advance widths of the characters in Helvetica, in font sizes: close enough to any text face to tell which letters
    fit into a stretch of ink."""
    return [_char_w(c, _FACE) if 0x20 < ord(c) < 0x250 else 0.6 for c in chars]


_FACE = _Font(1.0, "Helvetica", False, False)


def _words(read: Read, quad: np.ndarray, grey: np.ndarray, scale: float, lines: np.ndarray, holes: list) -> list:
    """The words of one line. The picture tells where the gaps are, the engine which characters there are and where it
    saw a space; the letters are then laid over the stretches of ink between the gaps so that their widths fit."""
    x0, y0 = np.floor(quad.min(0)).astype(int)
    x1, y1 = np.ceil(quad.max(0)).astype(int)
    pad = int(1.5 * scale)
    x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0), min(grey.shape[1], x1 + pad), min(grey.shape[0], y1)
    part = grey[y0:y1, x0:x1]
    chars = [(ch, p, at) for ch, p, at in read.chars if ch.strip()]
    if not chars or part.size == 0:
        return []
    # the edge of a stroke lies between its ink and the paper, nearer to the paper for thin ones; grey print has it later
    dark = float(np.percentile(part, 4))
    ink = (part < dark + 0.7 * (255.0 - dark)) & (lines[y0:y1, x0:x1] == 0)
    for bx0, by0, bx1, by1, _ in holes:         # a checkbox is not a letter
        ink[max(0, by0 - y0 - 2):max(0, by1 - y0 + 2), max(0, bx0 - x0 - 2):max(0, bx1 - x0 + 2)] = False
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    solid = [(sx, sy, sw, sh) for sx, sy, sw, sh, a in stats[1:] if a >= max(3, 0.25 * scale * scale)]
    # the border of a table cell at the end of the line is no letter
    high, wide = y1 - y0, x1 - x0
    solid = [q for q in solid if not (q[3] >= 0.8 * high and q[2] <= 0.12 * high and (q[0] <= 0.35 * high or q[0] + q[2] >= wide - 0.35 * high))
             or len(solid) == 1]
    solid = [q for q in solid if not (q[2] >= 0.6 * wide and q[3] <= 0.15 * high)]
    if not solid:
        return []
    tallest = float(np.percentile([s[3] for s in solid], 95))
    em = float(np.median([s[3] for s in solid if s[3] >= 0.8 * tallest])) / 0.74
    cols = np.zeros(x1 - x0 + 1, bool)
    for sx, _, sw, _ in solid:
        cols[sx:sx + sw] = True
    edges = np.flatnonzero(np.diff(np.concatenate([[False], cols, [False]]).astype(np.int8)))
    spans = [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]
    gaps = [b[0] - a[1] for a, b in zip(spans, spans[1:])]

    left, width = float(quad[:, 0].min()) - x0, float(np.ptp(quad[:, 0]))
    place = [left + width * at for _, _, at in chars]
    # the engine's words stand; where each ends on the picture is the widest gap near the place it saw the space
    starts, n = [0], 0
    for ch in read.text:
        if ch.isspace():
            if 0 < n < len(chars) and n != starts[-1]:
                starts.append(n)
        else:
            n += 1
    ends, last = [], -1
    for n in starts[1:]:
        at = (place[n - 1] + place[n]) / 2
        near = [(g - 0.5 * abs((spans[i][1] + spans[i + 1][0]) / 2 - at), i) for i, g in enumerate(gaps)
                if i > last and abs((spans[i][1] + spans[i + 1][0]) / 2 - at) <= 0.8 * em + g / 2]
        if near:
            last = max(near)[1]
            ends.append((spans[last][1], spans[last + 1][0]))
        else:
            ends.append((at, at))
    out = []
    for k, i in enumerate(starts):
        j = starts[k + 1] if k + 1 < len(starts) else len(chars)
        lo, hi = ends[k - 1][1] if k else 0, ends[k][0] if k < len(ends) else cols.size
        own = [sp for sp in spans if sp[1] > lo and sp[0] < hi and sp[1] - sp[0] > 0]
        for a, b, m, n in _missed(chars[i:j], place[i:j], own, em):
            inside = [s for s in solid if a <= s[0] + s[2] / 2 <= b]
            if inside:
                x_a, x_b = max(a, min(s[0] for s in inside)), min(b, max(s[0] + s[2] for s in inside))
                out.append(("".join(c for c, _, _ in chars[i + m:i + n]), x_a + x0, x_b + x0, min(s[1] for s in inside) + y0,
                            max(s[1] + s[3] for s in inside) + y0, statistics.fmean(p for _, p, _ in chars[i + m:i + n])))
            elif n > m:                         # its ink ran together with a neighbour's: its place is known roughly
                x_a, x_b = place[i + m] - 0.25 * em, place[i + n - 1] + 0.25 * em
                out.append(("".join(c for c, _, _ in chars[i + m:i + n]), x_a + x0, x_b + x0, min(s[1] for s in solid) + y0,
                            max(s[1] + s[3] for s in solid) + y0, statistics.fmean(p for _, p, _ in chars[i + m:i + n])))
    return out


def _missed(chars: list, place: list, spans: list, em: float) -> list:
    """One word of the engine, cut where it missed a space: [(x0, x1, first, last + 1 character)]. The letters are laid
    over the stretches of ink between wide gaps so that their widths fit; a gap is a space when it is clearly wider
    than what the two characters beside it leave between them anyway ("11" leaves a third of the font size)."""
    count = len(chars)
    if not spans:
        return [(0, 0, 0, count)]
    whole = [(spans[0][0], spans[-1][1], 0, count)]
    pieces, start = [], 0
    for i in range(len(spans)):
        if i == len(spans) - 1 or spans[i + 1][0] - spans[i][1] >= 0.17 * em:
            pieces.append((spans[start][0], spans[i][1]))
            start = i + 1
    if len(pieces) < 2 or count < len(pieces):
        return whole
    adv = np.concatenate([[0.0], np.cumsum(_widths([c for c, _, _ in chars]))])
    unit = sum(b - a for a, b in pieces) / max(adv[-1] - 0.12 * len(pieces), 0.3)
    best = np.full((len(pieces) + 1, count + 1), np.inf)
    came = np.zeros((len(pieces) + 1, count + 1), int)
    best[0][0] = 0.0
    for k, (a, b) in enumerate(pieces):
        for i in range(count + 1):
            if best[k][i] == np.inf:
                continue
            if best[k][i] + 0.45 < best[k + 1][i]:              # a scrap of a border, no letter
                best[k + 1][i], came[k + 1][i] = best[k][i] + 0.45, i
            for j in range(i + 1, count + 1):
                off = sum(max(a - place[m], place[m] - b, 0.0) for m in range(i, j))
                cost = best[k][i] + abs(max(adv[j] - adv[i] - 0.12, 0.05) * unit - (b - a)) / em + 1.2 * off / em
                cost += 0.6 if j < count and chars[j][0] in ".,:;)%" else 0.0       # no word starts with a full stop
                if cost < best[k + 1][j]:
                    best[k + 1][j], came[k + 1][j] = cost, i
    bounds, j = [count], count
    for k in range(len(pieces), 0, -1):
        j = came[k][j]
        bounds.insert(0, j)
    filled = [k for k in range(len(pieces)) if bounds[k + 1] > bounds[k]]
    pieces, bounds = [pieces[k] for k in filled], [bounds[k] for k in filled] + [count]
    out, first = [], 0
    for k in range(len(pieces)):
        if k < len(pieces) - 1:
            before, after = chars[bounds[k + 1] - 1][0], chars[bounds[k + 1]][0]
            extra = (pieces[k + 1][0] - pieces[k][1]) / em - _BEARING.get(before, _PLAIN)[1] - _BEARING.get(after, _PLAIN)[0]
            # faint points and hyphens inside "$1,250.00" or "10:30" leave holes that are no spaces
            point = before in ".,:/'" or after in ".,:;/'%"
            inside = before.isalpha() and after.islower()       # between two letters of a word a space is unlikely
            if extra < (0.32 if point else 0.24 if before.isdigit() and after.isdigit() else 0.2 if inside else 0.14):
                continue
        out.append((pieces[first][0], pieces[k][1], bounds[first], bounds[k + 1]))
        first = k + 1
    return out


# the empty space left and right of a character's ink, in font sizes (Helvetica)
_PLAIN = (0.05, 0.05)
_BEARING = {"1": (0.10, 0.19), "I": (0.09, 0.09), "i": (0.07, 0.07), "l": (0.07, 0.07), "j": (0.0, 0.07), "t": (0.02, 0.02),
            "r": (0.07, 0.01), "f": (0.02, 0.0), ".": (0.09, 0.09), ",": (0.08, 0.1), ":": (0.1, 0.1), ";": (0.09, 0.1),
            "'": (0.05, 0.05), "(": (0.07, 0.02), ")": (0.02, 0.07), "/": (0.0, 0.0), "T": (0.02, 0.02), "V": (0.0, 0.0),
            "Y": (0.0, 0.0), "A": (0.0, 0.0), "W": (0.0, 0.0), "v": (0.01, 0.01), "w": (0.0, 0.0), "y": (0.01, 0.01),
            "L": (0.08, 0.02), "-": (0.04, 0.04), "7": (0.04, 0.04), "J": (0.02, 0.07), "m": (0.07, 0.07)}


def _size(words: list) -> tuple:
    """(font size, baseline) of a line in pixels, from the heights of letters whose shape is known."""
    sizes, bases = [], []
    for text, _, _, top, bottom, _ in words:
        letters = [c for c in text if c.isalnum()]
        if not letters:
            continue
        low, tall = any(c in _LOW for c in text), any(c in _TALL for c in letters)
        h = bottom - top
        if not low:
            bases.append(bottom)
            sizes.append(h / (0.72 if tall else 0.53))
        elif tall:
            sizes.append(h / 0.93)
            bases.append(bottom - 0.21 * h / 0.93)
        else:
            sizes.append(h / 0.74)
            bases.append(bottom - 0.21 * h / 0.74)
    if not sizes:
        h = max(w[4] - w[3] for w in words)
        return h / 0.72, max(w[4] for w in words)
    return statistics.median(sizes), statistics.median(bases)


def _weight(grey: np.ndarray, words: list, size: float) -> float:
    """How thick the strokes of a line are, as a share of the font size."""
    x0, x1 = int(min(w[1] for w in words)), int(max(w[2] for w in words))
    y0, y1 = int(min(w[3] for w in words)), int(max(w[4] for w in words))
    part = 255 - grey[y0:y1, x0:x1].astype(np.float32)
    if part.size == 0:
        return 0.0
    ink = (part > 105).astype(np.uint8)
    edge = cv2.morphologyEx(ink, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).sum() / 2.0
    return float(part.sum() / 255.0 / max(edge, 1.0) / size)


def read_picture(grey: np.ndarray, dpi: float, idx: int = 0) -> tuple:
    """(PdfPage, Clean) of the picture of one page."""
    c = _one_sided(_upright(load(grey, dpi)))
    k = c.scale
    h, w = c.grey.shape
    pg = PdfPage(idx, w / k, h / k)
    c.grey, bands = dark_bands(c.grey, k)
    if bands and c.raw is not None:
        c.raw = dark_bands(c.raw, k)[0]
    quads = _detect(c.grey)
    hs, vs, used = rulings(c.grey, k)
    hs += [(float(y), a, b) for a, t, b, e in bands for y in (t, e)]
    vs += [(float(x), t, e) for a, t, b, e in bands for x in (a, b)]
    squares = boxes(c.grey, k)
    lined = [(q, crop) for q in quads if (crop := _crop(c.grey, q)) is not None]
    reads = _recognise([crop for _, crop in lined])
    if not lined:
        return pg, c
    if c.raw is not None:                   # grain was removed, and thin strokes with it: read the lines with it too
        again = _recognise([_crop(c.raw, q) for q, _ in lined])
        reads = [b if b.score > a.score + 0.005 else a for a, b in zip(reads, again)]
    if second_model():
        unsure = [i for i, r in enumerate(reads) if r.score < SURE]
        for raw in (False, True) if c.raw is not None else (False,):
            again = _recognise([_crop(c.raw if raw else c.grey, lined[i][0]) for i in unsure], True)
            for i, b in zip(unsure, again):
                if b.score > reads[i].score + MARGIN:
                    reads[i] = b
    lines = []
    for (q, _), r in zip(lined, reads):
        if r.score < 0.45 or not r.text.strip():
            continue
        ws = _words(r, q, c.grey, k, used, squares)
        if ws:
            size, base = _size(ws)
            size = min(size, 1.2 * float(np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2)
            lines.append((ws, size, base, _weight(c.grey, ws, size)))
    lines = _same_sizes(_steady(lines))
    heavy = _heavy(c.grey, lines)
    vs = _extend(vs, hs, c.grey, False, k)
    hs = _extend(hs, vs, c.grey, True, k)
    hs += closing_rules(hs, vs, k)
    hs += lost_rules(hs, vs, lines)
    for (ws, size, base, _), bolds in zip(lines, heavy):
        for (text, x0, x1, _, _, _), bold in zip(ws, bolds):
            text = _tidy(text)
            if text[:1] in _DOTS:
                text = text[1:] or "\u2022"
            if text:
                pg.words.append(PdfWord(text, x0 / k, x1 / k, (base - 0.93 * size) / k, (base + 0.22 * size) / k, base / k,
                                        size / k, "Helvetica-Bold" if bold else "Helvetica", bold, False))
        dot = _bullet(c.grey, used, ws, size, base)
        if dot is not None:
            x0, y0, x1, y1 = dot
            pg.words.append(PdfWord("\u2022", x0 / k, x1 / k, (base - 0.93 * size) / k, (base + 0.22 * size) / k, base / k, size / k,
                                    "Helvetica", False, False))
    # the edge of a stain beside a rule is no second rule
    vs = [v for v in vs if not any(o is not v and abs(o[0] - v[0]) < 6 * k and o[2] - o[1] > 2 * (v[2] - v[1])
                                   and o[1] <= v[1] + 3 * k and o[2] >= v[2] - 3 * k for o in vs)]
    pg.words = _own_script(pg.words)
    pg.hsegs = [Seg(True, p / k, a / k, b / k) for p, a, b in hs]
    pg.vsegs = [Seg(False, p / k, a / k, b / k) for p, a, b in vs]
    pg.fills = [Fill(a / k, t / k, b / k, e / k, (level,)) for a, t, b, e, level in shading(c.grey, k)]
    pg.fills += [Fill(a / k, t / k, b / k, e / k, (0.2,)) for a, t, b, e in bands]
    pg.checkboxes = [Checkbox(a / k, t / k, b / k, e / k, on) for a, t, b, e, on in squares]
    pg.has_graphics = True
    # words that were read with some certainty are print; what the engine makes of a scribble is dropped
    sure = [(w[1], w[3], w[2], w[4]) for ws, *_ in lines for w in ws if w[5] >= 0.8 and len(w[0]) > 1]
    signed = scribbles(c.grey, k, sure, used)
    pg.signatures = joined(signed)
    pg.words = [w for w in pg.words if not any(a <= (w.x0 + w.x1) / 2 <= b and t <= (w.top + w.bottom) / 2 <= e
                                               for a, t, b, e in pg.signatures)]
    return pg, c


SURE = 0.985         # a line read with a lower certainty is read again
MARGIN = -0.02       # how much surer the second reading must be


def _own_script(words: list) -> list:
    """Without the odd Chinese character the engine sees in a stain on a page of Latin print."""
    odd = lambda w: any(ord(ch) >= 0x2E80 and not 0xFB00 <= ord(ch) <= 0xFB06 for ch in w.text)
    return words if sum(map(odd, words)) > 0.1 * len(words) else [w for w in words if not odd(w)]


_DOTS = "\u2022\u00b7\u25cf\u2219\u30fb\uff65"


def _bullet(grey: np.ndarray, used: np.ndarray, words: list, size: float, base: float):
    """The box of a small dot, ring or square before a line, or None."""
    if words[0][0][:1] in _DOTS:
        return None
    x1 = int(words[0][1] - 0.18 * size)
    x0, y0, y1 = max(0, int(x1 - 2.6 * size)), int(base - 0.85 * size), int(base + 0.05 * size)
    part = (grey[y0:y1, x0:x1] < 215) & (used[y0:y1, x0:x1] == 0)
    if part.size == 0:
        return None
    n, _, stats, _ = cv2.connectedComponentsWithStats(part.astype(np.uint8), connectivity=8)
    # what is left of a vertical rule between two columns is no mark
    marks = [q for q in stats[1:] if q[4] >= max(4, 0.005 * size * size) and not (q[3] >= 0.8 * (y1 - y0) and q[2] <= 0.2 * size)]
    if len(marks) != 1:                 # nothing there, or a word
        return None
    x, y, w, h, area = marks[0]
    middle = base - (y0 + y + h / 2)
    if 0.1 * size <= max(w, h) <= 0.5 * size and max(w, h) <= max(1.45 * min(w, h), min(w, h) + 1.1) and 0.14 * size <= middle <= 0.6 * size \
            and area >= 0.45 * w * h and x > 0:
        return x0 + x, y0 + y, x0 + x + w, y0 + y + h
    return None


def _tidy(text: str) -> str:
    text = text.replace("\uff1a", ":").replace("\uff0c", ",").replace("\uff08", "(").replace("\uff09", ")")
    return re.sub(r"^[|\u2502]+|[|\u2502]+$", "", text) or ("|" if text else "")


def _heavy(grey: np.ndarray, lines: list) -> list:
    """Which words are bold: their strokes are a fifth thicker than those of the page's plain text. A short word (a
    number, "of") measures badly and goes with the words beside it."""
    weights = [[_weight(grey, [w], size) for w in ws] for ws, size, _, _ in lines]
    pairs = sorted((v, len(w[0])) for (ws, *_), vs in zip(lines, weights) for w, v in zip(ws, vs) if len(w[0]) > 2 and 0 < v < 1)
    if not pairs:
        return [[False] * len(ws) for ws, *_ in lines]
    # plain print is most of a page: the lower part of the scale is its middle
    third, run, plain = 0.4 * sum(n for _, n in pairs), 0, pairs[0][0]
    for v, n in pairs:
        run += n
        plain = v
        if run >= third:
            break
    out = []
    for (ws, *_), vs in zip(lines, weights):
        sure = [(v / plain, min(len(w[0]), 8)) if len(w[0]) > 2 and 0 < v < 1 else None for w, v in zip(ws, vs)]
        bolds = []
        for i in range(len(ws)):
            # a word counts double, its neighbours once, so that one badly measured word does not stand out
            near = [(sure[j][0], sure[j][1] * (2.5 if j == i else 1.0)) for j in (i - 1, i, i + 1) if 0 <= j < len(ws) and sure[j]]
            bolds.append(bool(near) and sum(r * n for r, n in near) / sum(n for _, n in near) > 1.2)
        # a heading is bold from end to end: over a whole line less is enough to tell
        told = [r for r in sure if r]
        if sum(n for _, n in told) >= 8 and min(r for r, _ in told) > 1.04 and sum(r * n for r, n in told) / sum(n for _, n in told) > 1.13:
            bolds = [True] * len(ws)
        # a lone number is bold when its strokes say so clearly
        if not any(sure) and vs and 0 < max(vs) < 1:
            bolds = [statistics.median(vs) > 1.42 * plain] * len(ws)
        out.append(bolds)
    return out


def _steady(lines: list) -> list:
    """Dirt and blur change the height of a line's letters more than its length: a size that does not go with the
    width of the text is taken from the width."""
    ratios = []
    for ws, size, _, _ in lines:
        units = sum(sum(_widths(w[0])) - 0.12 for w in ws)
        ratios.append(size / (sum(w[2] - w[1] for w in ws) / units) if units > 1.5 else None)
    known = sorted((r, sum(len(w[0]) for w in ws)) for r, (ws, *_) in zip(ratios, lines) if r)
    if len(known) < 5:
        return lines
    def at(share: float) -> float:
        run = 0
        for r, n in known:
            run += n
            if run >= share * sum(n for _, n in known):
                return r
        return known[-1][0]
    usual = at(0.5)
    # on a good scan heights can be trusted, and bold print is wider than plain
    far = 0.16 if at(0.85) - at(0.15) < 0.1 * usual else 0.08
    return [(ws, size * usual / r if r and not 1 - far <= r / usual <= 1 + far else size, base, weight)
            for (ws, size, base, weight), r in zip(lines, ratios)]


def _same_sizes(lines: list) -> list:
    """Measured sizes differ by a few per cent from line to line: lines of nearly one size get their median."""
    order = sorted(range(len(lines)), key=lambda i: lines[i][1])
    groups, cur = [], []
    for i in order:
        if cur and lines[i][1] > 1.07 * lines[cur[0]][1] and lines[i][1] > 1.03 * lines[cur[-1]][1] or \
                cur and lines[i][1] > 1.16 * lines[cur[0]][1]:
            groups.append(cur)
            cur = []
        cur.append(i)
    if cur:
        groups.append(cur)
    out = list(lines)
    for g in groups:
        size = statistics.median(lines[i][1] for i in g)
        for i in g:
            out[i] = (lines[i][0], size, lines[i][2], lines[i][3])
    return out
