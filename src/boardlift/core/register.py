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
