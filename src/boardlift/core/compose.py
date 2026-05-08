"""Paints all views of a board onto one canvas: final writing, sharpest zoom, nobody in front."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .register import Board
from .segment import Run
from .views import ViewStore, tidy

MAX_AREA = 45e6  # pixels per canvas; about 135 MB
MAX_SIDE = 16000


@dataclass
class Canvas:
    im: np.ndarray
    seen: np.ndarray
    z: float  # canvas pixels per board unit
    x0: float
    y0: float

    def place(self, b: Board, k: int) -> tuple[float, float, float]:
        """View k on the canvas: scale, left, top."""
        return b.s[k] * self.z, (b.t[k][0] - self.x0) * self.z, (b.t[k][1] - self.y0) * self.z
