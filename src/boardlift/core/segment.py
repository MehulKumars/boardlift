"""Splits a video into runs: stretches where the board stands still apart from writing and the presenter."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .job import Job
from .media import Video, bgr, sample, window

SMALL_W = 480
KEEP = 10  # full-size frames kept per run


@dataclass
class Run:
    id: int
    s: int
    e: int
    t0: float
    t1: float
    layout: int = -1
    frames: list[int] = field(default_factory=list)
    steady: bool = True  # False: caught in the middle of a scroll or an animation

    @property
    def n(self) -> int:
        return self.e - self.s + 1

    @property
    def seconds(self) -> float:
        return self.t1 - self.t0


@dataclass
class Layout:
    """A stretch of video in which the presenter stays in roughly the same area."""

    s: int
    e: int
    zone: np.ndarray  # bool, small size; True where the presenter (or another moving overlay) lives
    overlay: np.ndarray | None = None  # bool, full size; static parts drawn over the slides (webcam room, toolbar)
    cam: tuple[int, int, int, int] | None = None  # a webcam picture, in small-size pixels

    def box(self, shape: tuple[int, int], grow: float = 0.06) -> tuple[int, int, int, int] | None:
        """Zone as (x0, y0, x1, y1) in full-size pixels, grown a little."""
        ys, xs = np.where(self.zone)
        if len(xs) == 0:
            return None
        h, w = shape
        fx, fy = w / self.zone.shape[1], h / self.zone.shape[0]
        gx, gy = grow * w, grow * h
        return max(0, int(xs.min() * fx - gx)), max(0, int(ys.min() * fy - gy)), min(w, int((xs.max() + 1) * fx + gx)), min(h, int((ys.max() + 1) * fy + gy))


@dataclass
class Samples:
    ts: np.ndarray
    small: np.ndarray  # uint8 [n, h, w]
    dir: Path

    def path(self, i: int) -> Path:
        return self.dir / f"{i:06d}.jpg"

    def load(self, i: int) -> np.ndarray:
        im = cv2.imread(str(self.path(i)))
        if im is None:
            raise FileNotFoundError(self.path(i))
        return im
