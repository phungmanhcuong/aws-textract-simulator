"""Scanned PDFs of many qualities, made from the benchmark's PDFs, whose content is known.

    scan(pdf_bytes, page, quality, seed) -> a PDF whose page is one picture (no text layer)

Every quality is what a scanner, a fax or a phone does to a page; the same seed gives the same picture.
Needs pypdfium2, numpy, Pillow and opencv."""
from __future__ import annotations

import functools
import io

import cv2
import numpy as np
import pypdfium2
from PIL import Image


@functools.lru_cache(maxsize=8)
def _render(data: bytes, page: int, dpi: int) -> np.ndarray:
    doc = pypdfium2.PdfDocument(data)
    try:
        return np.asarray(doc[page].render(scale=dpi / 72, grayscale=True).to_pil().convert("L"))
    finally:
        doc.close()


def _turn(im: np.ndarray, degrees: float, paper: int = 255) -> np.ndarray:
    h, w = im.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=paper)


def _noise(im: np.ndarray, rnd, sigma: float, specks: float = 0.0) -> np.ndarray:
    out = im.astype(np.float32) + rnd.normal(0, sigma, im.shape)
    if specks:
        spots = rnd.random(im.shape)
        out[spots < specks / 2] = 0
        out[spots > 1 - specks / 2] = 255
    return np.clip(out, 0, 255).astype(np.uint8)


def _shade(im: np.ndarray, dark: float) -> np.ndarray:
    """Uneven light: bright in one corner, darker towards the other."""
    h, w = im.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return (im * (1.0 - dark * (0.6 * x / w + 0.4 * y / h) ** 1.3)).astype(np.uint8)


def _faded(im: np.ndarray, ink: int, paper: int) -> np.ndarray:
    return (ink + im.astype(np.float32) / 255 * (paper - ink)).astype(np.uint8)


def _photo(im: np.ndarray, rnd) -> np.ndarray:
    """A page on a desk, photographed from an angle with a phone."""
    h, w = im.shape
    pad = int(0.06 * w)
    desk = np.full((h + 2 * pad, w + 2 * pad), 95, np.uint8)
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    push = rnd.uniform(-0.028, 0.028, (4, 2)) * w
    target = np.float32(corners + pad + push)
    m = cv2.getPerspectiveTransform(corners, target)
    page = cv2.warpPerspective(im, m, desk.shape[::-1], flags=cv2.INTER_CUBIC, borderValue=0)
    mask = cv2.warpPerspective(np.full_like(im, 255), m, desk.shape[::-1])
    out = np.where(mask > 127, page, desk)
    return _noise(_shade(cv2.GaussianBlur(out, (0, 0), 0.8), 0.45), rnd, 5)


def _dirty(im: np.ndarray, rnd) -> np.ndarray:
    """The other side of the sheet showing through, a fold, a ring of coffee and two punch holes."""
    h, w = im.shape
    out = np.minimum(im.astype(np.float32), 255 - 0.16 * (255 - np.fliplr(im).astype(np.float32)))
    fold = np.exp(-((np.arange(h) - h / 2) / 6.0) ** 2)[:, None]
    out = out * (1 - 0.3 * fold)
    y, x = np.mgrid[0:h, 0:w]
    ring = np.abs(np.hypot(x - 0.62 * w, y - 0.36 * h) - 0.13 * w) < 0.012 * w
    out[ring] *= 0.75
    for cy in (0.35, 0.65):
        out[np.hypot(x - 0.03 * w, y - cy * h) < 0.012 * w] = 30
    return _noise(np.clip(out, 0, 255).astype(np.uint8), rnd, 4)


def _worst(im: np.ndarray, rnd) -> np.ndarray:
    return _noise(_shade(cv2.GaussianBlur(_turn(_faded(im, 60, 235), 1.4, 235), (0, 0), 0.6), 0.3), rnd, 12, 0.002)


# name: (dots per inch, JPEG quality (0: lossless, 1 bit: "1"), what happens to the page)
QUALITIES = {
    "clean_300": (300, 90, lambda im, r: im),
    "dpi_150": (150, 80, lambda im, r: im),
    "dpi_100": (100, 80, lambda im, r: im),
    "dpi_75": (75, 85, lambda im, r: im),
    "tilt_2": (200, 80, lambda im, r: _turn(im, 2.0)),
    "tilt_6": (200, 80, lambda im, r: _turn(im, -6.0)),
    "sideways": (200, 80, lambda im, r: np.rot90(im)),
    "upside_down": (200, 80, lambda im, r: np.rot90(im, 2)),
    "faded": (200, 80, lambda im, r: _noise(_faded(im, 178, 232), r, 3)),
    "noisy": (150, 70, lambda im, r: _noise(im, r, 28, 0.02)),
    "blurred": (150, 80, lambda im, r: cv2.GaussianBlur(im, (0, 0), 1.7)),
    "jpeg_low": (120, 9, lambda im, r: im),
    "fax": (200, 1, lambda im, r: _fax(im, r)),
    "shadow": (200, 75, lambda im, r: _noise(_shade(_faded(im, 20, 240), 0.72), r, 4)),
    "photo": (220, 70, _photo),
    "dirty": (200, 75, _dirty),
    "worst": (110, 35, _worst),
}


def _fax(im: np.ndarray, rnd) -> np.ndarray:
    """Black and white, every second line lost (204 x 98 dots per inch), a few specks."""
    h, w = im.shape
    low = cv2.resize(im, (w, h // 2), interpolation=cv2.INTER_AREA)
    bits = np.where(_noise(low, rnd, 12) > 150, 255, 0).astype(np.uint8)
    bits[rnd.random(bits.shape) < 0.0008] = 0
    return cv2.resize(bits, (w, h), interpolation=cv2.INTER_NEAREST)


def picture(data: bytes, page: int, quality: str, seed: int = 1) -> tuple:
    """(the scan as a Pillow picture, dots per inch)."""
    dpi, _, change = QUALITIES[quality]
    rnd = np.random.default_rng(seed + sum(map(ord, quality)) * 1000)
    return Image.fromarray(np.ascontiguousarray(change(_render(data, page, dpi), rnd))), dpi


def scan(data: bytes, page: int, quality: str, seed: int = 1) -> bytes:
    im, dpi = picture(data, page, quality, seed)
    jpeg = QUALITIES[quality][1]
    buf = io.BytesIO()
    if jpeg == 1:
        im = im.convert("1")
    im.save(buf, "PDF", resolution=dpi, **({} if jpeg == 1 else {"quality": jpeg}))
    return buf.getvalue()
