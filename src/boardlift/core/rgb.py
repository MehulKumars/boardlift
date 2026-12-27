"""Brightest and darkest channel of every pixel. NumPy's own `max(2)` takes ten times as long on a picture."""

from __future__ import annotations

import cv2
import numpy as np


def top(im: np.ndarray) -> np.ndarray:
    a, b, c = cv2.split(im)
    return cv2.max(cv2.max(a, b), c)


def low(im: np.ndarray) -> np.ndarray:
    a, b, c = cv2.split(im)
    return cv2.min(cv2.min(a, b), c)
