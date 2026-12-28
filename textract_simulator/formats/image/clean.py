"""Make the picture of a page easy to read: even light, straight, the right way up, without the other side showing
through. Every step keeps the transform back to the picture as it came, so boxes can be given in its coordinates."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

DPI = 200                   # the resolution pages are read at
PAPER = 255


@dataclass
class Clean:
    grey: np.ndarray                                    # 0 ink, 255 paper
    scale: float                                        # pixels per point of the page
    back: np.ndarray = field(default_factory=lambda: np.eye(3))     # homography: clean pixels -> original pixels
    size: tuple = (0, 0)                                # original (width, height) in pixels
    turned: bool = False                                # `back` is more than a change of scale
    raw: Optional[np.ndarray] = None                    # the same picture with its grain, when grain was removed


def _warp(c: Clean, m: np.ndarray, size: tuple) -> Clean:
    """Apply the homography m (old clean pixels -> new clean pixels)."""
    turn = lambda im: cv2.warpPerspective(im, m, size, flags=cv2.INTER_CUBIC, borderValue=PAPER)
    return Clean(turn(c.grey), c.scale, c.back @ np.linalg.inv(m), c.size, True, None if c.raw is None else turn(c.raw))


def page_corners(grey: np.ndarray):
    """The four corners of a sheet photographed on a darker background, or None when the picture is all page."""
    h, w = grey.shape
    k = 600 / max(h, w)
    small = cv2.GaussianBlur(cv2.resize(grey, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), (0, 0), 3)
    rim = np.concatenate([small[:4].ravel(), small[-4:].ravel(), small[:, :4].ravel(), small[:, -4:].ravel()])
    level, mask = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if np.mean(rim > level) > 0.25:                     # the rim is as light as the page: no background visible
        return None
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    shapes, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not shapes:
        return None
    hull = cv2.convexHull(max(shapes, key=cv2.contourArea))
    if cv2.contourArea(hull) < 0.4 * small.size:
        return None
    for eps in (0.01, 0.02, 0.03, 0.05):
        quad = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
        if len(quad) == 4:
            pts = quad.reshape(4, 2).astype(np.float32)
            order = np.argsort(np.arctan2(*(pts - pts.mean(0)).T[::-1]))        # clockwise from the top left
            pts = pts[order]
            pts = np.roll(pts, -int(np.argmin(pts.sum(1))), axis=0)
            return pts / k
    return None


def flatten(c: Clean) -> Clean:
    """A photographed sheet as if seen from straight above."""
    q = page_corners(c.grey)
    if q is None:
        return c
    side = lambda a, b: float(np.linalg.norm(q[a] - q[b]))
    w, h = int(max(side(0, 1), side(3, 2))), int(max(side(0, 3), side(1, 2)))
    if min(w, h) < 100:
        return c
    m = cv2.getPerspectiveTransform(q.astype(np.float32), np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return _warp(c, m, (w, h))


def noise_level(grey: np.ndarray) -> tuple:
    """(standard deviation of the paper's grain, share of lonely specks: dark points with nothing dark around them)."""
    med = cv2.medianBlur(grey, 3)
    flat = cv2.GaussianBlur(med, (0, 0), 2)
    calm = np.abs(med.astype(np.int16) - flat) < 4
    if calm.sum() < 1000:
        return 0.0, 0.0
    d = (grey.astype(np.int16) - med)[calm]
    return float(1.4826 * np.median(np.abs(d))), float(np.mean(_lonely(grey)))


def _lonely(grey: np.ndarray) -> np.ndarray:
    dark = (grey < 128).astype(np.float32)
    return (dark > 0) & (cv2.boxFilter(dark, -1, (11, 11), normalize=False) <= 3.5)


def quiet(grey: np.ndarray) -> np.ndarray:
    """Without specks and grain. Done at the picture's own resolution: enlarged, a speck looks like a stroke. Small
    print is full of single dark points too, so specks count only where they lie alone on the paper."""
    grain, specks = noise_level(grey)
    if specks > 0.0001:
        med = cv2.medianBlur(grey, 3)
        if grain > 4:                   # salt and pepper all over the page: in the letters too
            far = np.abs(grey.astype(np.int16) - med) > max(45.0, 3.5 * grain)
            around = cv2.boxFilter((grey < 128).astype(np.float32), -1, (3, 3), normalize=False)
            alone = np.where(grey < 128, around <= 2.2, around >= 6.8)
            grey = np.where(far & alone, med, grey).astype(np.uint8)
        else:
            grey = np.where(_lonely(grey), med, grey).astype(np.uint8)
    if grain > 4:
        grey = cv2.fastNlMeansDenoising(grey, None, h=float(min(1.0 * grain + 2, 30)), templateWindowSize=5, searchWindowSize=15)
    return grey


def even(grey: np.ndarray, scale: float) -> np.ndarray:
    """Even light and full contrast: divide by the paper's brightness around every point, then stretch so that the
    page's ink is black."""
    k = 0.25
    small = cv2.resize(grey, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    reach = max(5, int(26 * scale * k)) | 1             # wider than a table row is high, so that shading survives
    paper = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach)))
    paper = cv2.GaussianBlur(cv2.medianBlur(paper, min(reach, 31) | 1), (0, 0), reach / 3)
    paper = cv2.resize(paper, grey.shape[::-1], interpolation=cv2.INTER_LINEAR).astype(np.float32)
    out = np.clip(grey / np.maximum(paper, 1) * 255.0, 0, 255)
    dark = out[out < 200]
    ink = float(np.percentile(dark, 12)) if dark.size > 0.002 * out.size else float(np.percentile(out, 0.6))
    if ink > 40:
        out = np.clip((out - ink) / max(250.0 - ink, 20.0) * 255.0, 0, 255)
    return out.astype(np.uint8)


def load(grey: np.ndarray, dpi: float) -> Clean:
    """The picture at the reading resolution, flattened and evenly lit (not yet turned)."""
    h, w = grey.shape
    k = min(DPI / dpi, max(1.0, (24e6 / max(h * w, 1)) ** 0.5), 5.0)      # not beyond 24 million pixels
    dpi = k * dpi                                                       # what it is read at
    calm = quiet(grey)
    c = flatten(Clean(calm, dpi / 72.0, size=(w, h), raw=None if calm is grey else grey))
    if abs(k - 1) > 0.05:
        nh, nw = int(round(c.grey.shape[0] * k)), int(round(c.grey.shape[1] * k))
        how = cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC
        m = np.diag([nw / c.grey.shape[1], nh / c.grey.shape[0], 1.0])
        c.back = c.back @ np.linalg.inv(m)
        c.grey = cv2.resize(c.grey, (nw, nh), interpolation=how)
        c.raw = None if c.raw is None else cv2.resize(c.raw, (nw, nh), interpolation=how)
    c.grey = even(c.grey, c.scale)
    c.raw = None if c.raw is None else even(c.raw, c.scale)
    return c


def quarter_turn(c: Clean, times: int) -> Clean:
    """Turn counter-clockwise by times x 90 degrees."""
    h, w = c.grey.shape
    m = {1: np.float64([[0, 1, 0], [-1, 0, w - 1], [0, 0, 1]]), 2: np.float64([[-1, 0, w - 1], [0, -1, h - 1], [0, 0, 1]]),
         3: np.float64([[0, -1, h - 1], [1, 0, 0], [0, 0, 1]])}.get(times % 4)
    if m is None:
        return c
    turn = lambda im: np.ascontiguousarray(np.rot90(im, times))
    return Clean(turn(c.grey), c.scale, c.back @ np.linalg.inv(m), c.size, True, None if c.raw is None else turn(c.raw))


def straighten(c: Clean, degrees: float) -> Clean:
    """Turn so that lines of text that rise by `degrees` run level; the picture grows so that nothing is cut off."""
    if abs(degrees) < 0.12:
        return c
    h, w = c.grey.shape
    m = np.vstack([cv2.getRotationMatrix2D((w / 2, h / 2), -degrees, 1.0), [0, 0, 1]])
    return _warp(c, m, (w, h))
