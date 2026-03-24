"""One clean picture per run: the newest writing, with the presenter voted out."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .job import Job
from .media import Video, bgr, window
from .presenter import Masker
from .segment import Layout, Run, Samples


class ViewStore:
    """Clean views on disk: colour as JPEG, coverage as PNG (255 = board visible there at least once)."""

    def __init__(self, d: Path):
        self.d = d
        d.mkdir(parents=True, exist_ok=True)

    def save(self, k: int, im: np.ndarray, seen: np.ndarray) -> None:
        cv2.imwrite(str(self.d / f"{k:05d}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 95])
        cv2.imwrite(str(self.d / f"{k:05d}.png"), seen.astype(np.uint8) * 255)

    def load(self, k: int) -> tuple[np.ndarray, np.ndarray]:
        im = cv2.imread(str(self.d / f"{k:05d}.jpg"))
        m = cv2.imread(str(self.d / f"{k:05d}.png"), cv2.IMREAD_GRAYSCALE)
        if im is None or m is None:
            raise FileNotFoundError(self.d / f"{k:05d}")
        return im, m > 127
