"""Finds views that show the same board at another zoom or scroll position, and places them on one canvas."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .job import Job
from .segment import Run
from .views import ViewStore

FW = 960  # features are taken at this width


@dataclass
class Feat:
    g: np.ndarray
    ok: np.ndarray
    pt: np.ndarray
    de: np.ndarray
    ink: np.ndarray
    f: float  # full-size pixels per feature pixel


@dataclass
class Edge:
    i: int
    j: int
    inliers: int
    s: float  # x_j = s * x_i + t (full-size pixels)
    t: np.ndarray
    a_in_b: float
    b_in_a: float
    overlap: float
    p: np.ndarray
    q: np.ndarray

    @property
    def weight(self) -> float:
        return self.inliers * max(self.a_in_b, self.b_in_a) * (1 + self.overlap)


@dataclass
class Board:
    views: list[int]
    s: np.ndarray  # canvas = s * x + t per view
    t: np.ndarray
    flags: dict = field(default_factory=dict)


def ink(g: np.ndarray, sigma: float = 9, level: int = 28) -> np.ndarray:
    """Strokes and edges, dark on light or light on dark alike."""
    return (cv2.absdiff(g, cv2.GaussianBlur(g, (0, 0), sigma)) > level).astype(np.uint8)


def features(im: np.ndarray, seen: np.ndarray, n: int = 1800) -> Feat:
    H, W = seen.shape
    f = W / FW
    size = (FW, max(2, round(H / f)))
    g = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_AREA)
    ok = cv2.resize(seen.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    ok[:4], ok[-6:], ok[:, :4], ok[:, -4:] = 0, 0, 0, 0
    ok = cv2.erode(ok, np.ones((5, 5), np.uint8))
    # paint covered areas in the colour of the paper, or their outline would count as writing
    if not ok.all() and ok.any():
        g[ok == 0] = int(np.median(g[ok > 0]))
    kp, de = cv2.SIFT_create(n, contrastThreshold=0.03).detectAndCompute(g, ok)
    if de is None:
        de = np.zeros((0, 128), np.float32)
    return Feat(g, ok, np.float32([k.pt for k in kp]).reshape(-1, 2), np.sqrt(de / (de.sum(1, keepdims=True) + 1e-6)).astype(np.float32), ink(g) * ok, f)
