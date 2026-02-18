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
