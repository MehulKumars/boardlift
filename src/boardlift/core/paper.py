"""Works on finished boards: cut them into pages, fill covered spots, trim, judge what is still hidden."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Cut:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0


def strokes(im: np.ndarray, seen: np.ndarray | None = None) -> np.ndarray:
    """Where there is writing or line art. Big pictures are judged at half size; that is plenty and four times faster."""
    h, w = im.shape[:2]
    if max(h, w) > 3000:
        half = (w // 2, h // 2)
        s = None if seen is None else cv2.resize(seen.astype(np.uint8), half, interpolation=cv2.INTER_NEAREST) > 0
        return cv2.resize(strokes(cv2.resize(im, half, interpolation=cv2.INTER_AREA), s).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) if im.ndim == 3 else im
    m = (cv2.absdiff(g, cv2.medianBlur(g, 9) if min(g.shape) > 9 else g) > 26) | (cv2.absdiff(g, cv2.GaussianBlur(g, (0, 0), 7)) > 30)
    if seen is not None:
        m &= cv2.erode(seen.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return m


def paper_color(im: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """The colour most of the board has."""
    s = im[seen]
    if len(s) == 0:
        return np.array([255, 255, 255], np.uint8)
    s = s[:: max(1, len(s) // 200_000)]
    q = (s >> 3).astype(np.int32)
    key = (q[:, 0] << 10) | (q[:, 1] << 5) | q[:, 2]
    top = np.bincount(key).argmax()
    return np.median(s[key == top], 0).astype(np.uint8)


def margins(im: np.ndarray, seen: np.ndarray, view: tuple[float, float] | None = None) -> np.ndarray:
    """The flat grey or black area PDF viewers put around pages.

    It has no writing on it and reaches the rim of what we know of the board, which is how it differs from a dark box
    on a slide.
    """
    H, W = seen.shape
    f = max(1.0, max(H, W) / 1500)
    size = (max(1, round(W / f)), max(1, round(H / f)))
    vw, vh = (view[0] / f, view[1] / f) if view else size
    small = cv2.resize(im, size, interpolation=cv2.INTER_AREA)
    ok = cv2.resize(seen.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST) > 0
    m = _margin(small, ok)
    if not m.any():
        return np.zeros((H, W), bool)
    # pages are big. If only small pieces are left, these weren't margins but the background between panels
    cuts = _pieces(ok & ~m, strokes(small, ok), vw, vh)
    if not cuts or max(c.w * c.h for c in cuts) < 0.3 * vw * vh:
        return np.zeros((H, W), bool)
    return cv2.resize(m.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST) > 0


def split(im: np.ndarray, seen: np.ndarray, view: tuple[float, float] | None = None) -> list[Cut]:
    """Finds the pages on a board, after `margins` were taken out. `view` is the size of one screen on this board."""
    H, W = seen.shape
    f = max(1.0, max(H, W) / 1500)
    sw, sh = max(1, round(W / f)), max(1, round(H / f))
    vw, vh = (view[0] / f, view[1] / f) if view else (sw, sh)
    small = cv2.resize(im, (sw, sh), interpolation=cv2.INTER_AREA)
    ok = cv2.resize(seen.astype(np.uint8), (sw, sh), interpolation=cv2.INTER_NEAREST) > 0
    if not ok.any():
        return []
    ink = strokes(small, ok)
    cuts = _pieces(ok & ~_gaps(small, ok, vh), ink, vw, vh)
    if len(cuts) > 1:  # a sliver of the next page
        big = [c for c in cuts if c.h > 0.22 * vh or c.w < 0.3 * vw]
        cuts = big or cuts
    out = [Cut(int(c.x0 * f), int(c.y0 * f), min(W, int(c.x1 * f) + 1), min(H, int(c.y1 * f) + 1)) for c in cuts]
    return sorted(out, key=lambda c: (round(c.y0 / max(1, 0.25 * H)), c.x0)) if out else [Cut(0, 0, W, H)]
