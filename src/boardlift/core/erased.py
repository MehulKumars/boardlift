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
