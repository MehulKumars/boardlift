"""Finds writing that was wiped off again: worked examples, side notes, things a "final state" page would lose."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

from .compose import Canvas
from .job import Job
from .media import Video, still
from .presenter import Masker
from .register import Board, ink
from .segment import Layout, Run, Samples
from .views import ViewStore


@dataclass
class Moment:
    board: int
    run: int
    t: float
    area: float  # share of the picture that is lost writing
    box: tuple[float, float, float, float]  # 0..1 of the picture


def _writing(lost: np.ndarray) -> tuple[float, tuple[float, float, float, float]] | None:
    """Keeps pen strokes; drops mouse cursors, menus and highlighter edges."""
    h, w = lost.shape
    m = lost.astype(np.uint8)
    solid = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((max(5, w // 60),) * 2, np.uint8))
    if solid.sum() > 0.3 * max(1, m.sum()):
        return None
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((max(3, w // 90),) * 2, np.uint8)))
    ok = [k for k in range(1, n) if st[k][4] > 0.00009 * h * w]
    if not ok:
        return None
    real = m[np.isin(lab, ok)].sum() / (h * w)
    x0, y0 = min(st[k][0] for k in ok), min(st[k][1] for k in ok)
    x1, y1 = max(st[k][0] + st[k][2] for k in ok), max(st[k][1] + st[k][3] for k in ok)
    if real < 0.0016 or (x1 - x0) < 0.06 * w or len(ok) < 3:
        return None
    return float(real), (x0 / w, y0 / h, x1 / w, y1 / h)


def _patches(g: np.ndarray, last: np.ndarray) -> np.ndarray:
    """Solid areas that differ: highlighter, a selection box, a menu or tool palette. Pen strokes are thin."""
    w = g.shape[1]
    d = (cv2.absdiff(g, last) > 12).astype(np.uint8)
    solid = cv2.morphologyEx(d, cv2.MORPH_OPEN, np.ones((w // 64 | 1,) * 2, np.uint8))
    return cv2.dilate(solid, np.ones((w // 60 | 1,) * 2, np.uint8)) > 0
